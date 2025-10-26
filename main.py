from google.cloud import storage
import os
import zipfile
import shutil
import subprocess
import datetime
import sys

def download_gcs_bucket(bucket_name: str, local_dir: str):
    client = storage.Client()
    bucket = client.bucket(bucket_name)
    blobs = client.list_blobs(bucket_name)

    for blob in blobs:
        if blob.name.endswith("/"):
            continue

        local_path = os.path.join(local_dir, blob.name)
        os.makedirs(os.path.dirname(local_path), exist_ok=True)

        print(f"Downloading: gs://{bucket_name}/{blob.name} -> {local_path}")
        blob.download_to_filename(local_path)

    print("✅ すべてのファイルをダウンロードしました。")

def extract_all_zip_files(src_dir: str, dest_dir: str):
    for root, _, files in os.walk(src_dir):
        for file in files:
            if not file.endswith(".zip"):
                continue
            zip_path = os.path.join(root, file)
            relative_path = os.path.relpath(zip_path, src_dir)
            top_folder = relative_path.split(os.sep)[0]
            extract_dir = os.path.join(dest_dir, top_folder)
            os.makedirs(extract_dir, exist_ok=True)

            print(f"Extracting: {zip_path} → {extract_dir}")
            with zipfile.ZipFile(zip_path, "r") as zip_ref:
                zip_ref.extractall(extract_dir)

    print("✅ すべてのZIPファイルを展開しました。")

def overwrite_folder(src_dir: str, dest_dir: str):
    # --- ① 削除フェーズ ---
    for root, dirs, files in os.walk(dest_dir, topdown=False):
        if ".git" in root.split(os.sep):
            continue
        for file in files:
            dest_path = os.path.join(root, file)
            if ".git" in dest_path.split(os.sep):
                continue
            relative_path = os.path.relpath(dest_path, dest_dir)
            src_path = os.path.join(src_dir, relative_path)
            if not os.path.exists(src_path):
                os.remove(dest_path)
                print(f"🗑️ Deleted file: {dest_path}")
        for d in dirs:
            dest_path = os.path.join(root, d)
            if d == ".git":
                continue
            relative_path = os.path.relpath(dest_path, dest_dir)
            src_path = os.path.join(src_dir, relative_path)
            if not os.path.exists(src_path):
                shutil.rmtree(dest_path)
                print(f"🗑️ Deleted folder: {dest_path}")

    # --- ② コピー・上書きフェーズ ---
    for root, _, files in os.walk(src_dir):
        for file in files:
            src_path = os.path.join(root, file)
            relative_path = os.path.relpath(src_path, src_dir)
            dest_path = os.path.join(dest_dir, relative_path)
            if ".git" in dest_path.split(os.sep):
                continue
            os.makedirs(os.path.dirname(dest_path), exist_ok=True)
            shutil.copy2(src_path, dest_path)
            print(f"Copied: {src_path} → {dest_path}")

    print("✅ 完全同期完了（.git 除外）：srcの内容でdestを更新しました。")

def _run(cmd, cwd=None):
    print("+", " ".join(cmd))
    res = subprocess.run(cmd, cwd=cwd, text=True, capture_output=True)
    if res.returncode != 0:
        raise RuntimeError(
            f"Command failed: {' '.join(cmd)}\n"
            f"STDOUT:\n{res.stdout}\nSTDERR:\n{res.stderr}"
        )
    return res.stdout.strip()

def git_clone_if_needed(target_dir: str, branch: str = "main"):
    """
    target_dir が未クローンなら clone する。存在する場合は何もしない（Job想定の最小挙動）。
    優先度: GIT_REMOTE_URL > (GIT_USER/GIT_REPO/GIT_TOKEN)
    """
    if os.path.isdir(os.path.join(target_dir, ".git")):
        print(f"Repo already exists at {target_dir}. Skipping clone.")
        return

    remote_url = os.environ.get("GIT_REMOTE_URL", "").strip()
    if not remote_url:
        # user = os.environ.get("GIT_USER", "")
        # repo = os.environ.get("GIT_REPO", "")
        # token = os.environ.get("GIT_TOKEN", "")
        user="sayuxxx" # 環境変数でマスクする
        repo = "test"
        token = "github_pat_xxx"

        if user and repo:
            if token:
                remote_url = f"https://{user}:{token}@github.com/{user}/{repo}.git"
                display = f"https://{user}:***@github.com/{user}/{repo}.git"
            else:
                remote_url = f"https://github.com/{user}/{repo}.git"
                display = remote_url
        else:
            raise RuntimeError("GIT_REMOTE_URL もしくは GIT_USER/GIT_REPO(＋GIT_TOKEN) を設定してください。")
    else:
        # 表示用（トークンは伏せる）
        display = remote_url.replace(os.environ.get("GIT_TOKEN",""), "***") if os.environ.get("GIT_TOKEN") else remote_url

    os.makedirs(os.path.dirname(os.path.abspath(target_dir)), exist_ok=True)
    print(f"Cloning: {display} → {target_dir} (branch: {branch})")
    _run(["git", "clone", "--single-branch", "--branch", branch, "--depth", "1", remote_url, target_dir])

def git_auto_push(repo_dir: str, branch: str = "main"):
    status = _run(["git", "status", "--porcelain"], repo_dir)
    if status == "":
        print("No changes to commit. ✅")
        return
    _run(["git", "add", "."], repo_dir)
    ts = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    msg = f"Auto-update from GCS on {ts}"
    _run(["git", "commit", "-m", msg], repo_dir)
    _run(["git", "push", "origin", branch], repo_dir)
    print("🚀 Git push 完了！")

if __name__ == "__main__":
    # ===== パス設定 =====
    bucket_name = "gcf-gitpush-tmp1"
    tmp_dir = "./gcf-gitpush-tmp1"
    finalize_dir = "./gcf-gitpush-finalize"
    git_clone_dir = "./test"
    # branch = os.environ.get("GIT_BRANCH", "main") 環境変数でマスクする
    branch ="main" # 環境変数でマスクする

    # ① GCSからダウンロード
    download_gcs_bucket(bucket_name, tmp_dir)

    # ② ZIPファイルを展開
    extract_all_zip_files(tmp_dir, finalize_dir)

    # ②.5 Git リポジトリを用意（未クローンなら clone）
    git_clone_if_needed(git_clone_dir, branch=branch)

    # ③ ローカルのGitフォルダに完全同期（.git除外）
    overwrite_folder(finalize_dir, git_clone_dir)

    # ④ Git push（remote URL に PAT が埋め込まれている前提 or 資格情報ヘルパ）
    git_auto_push(git_clone_dir, branch=branch)
