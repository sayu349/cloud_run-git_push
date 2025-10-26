FROM python:3.13
USER root

RUN apt-get update

RUN apt-get install -y vim
RUN apt-get install -y git

RUN git config --global user.email sayu10370@gmail.com
RUN git config --global user.name sayu349

RUN pip install --upgrade pip
RUN pip install --no-cache-dir google-cloud-storage


WORKDIR /app
COPY main.py /app/main.py

CMD ["python", "main.py"]