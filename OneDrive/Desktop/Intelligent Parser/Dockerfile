# Use official Python base image
FROM python:3.10-slim

# Set working directory inside container
WORKDIR /app

# Copy .env file into container
COPY .env /app/.env

# Copy only requirements first for better cache
COPY requirements.txt /app/requirements.txt

# Install dependencies
RUN pip install --no-cache-dir -r /app/requirements.txt

# Copy all backend project files
COPY backend /app/backend

# Set PYTHONPATH to recognize backend as base
ENV PYTHONPATH=/app/backend


# Expose port
EXPOSE 8000

# Run Uvicorn server
CMD ["uvicorn", "src.main:app", "--host", "0.0.0.0", "--port", "8000", "--reload"]
