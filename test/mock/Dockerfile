FROM python:3.12-slim
RUN pip install --no-cache-dir aiosmtpd==1.4.6
COPY smtp.py /app/mock_smtp.py
WORKDIR /app
EXPOSE 1025
CMD ["python", "-m", "aiosmtpd", "--nosetuid", "--listen", "0.0.0.0:1025", "--class", "mock_smtp.Sink"]
