# Deploying Pullout on AWS

Pullout is packaged as a single Docker container running FastAPI, `yt-dlp`, `ffmpeg`, and the static frontend.

## Option A: AWS EC2 + Docker Compose + Nginx (Recommended)

EC2 is ideal for video downloading because it gives you persistent EBS disk space for `ffmpeg` merging, no serverless request timeout limits, and straightforward HTTPS setup.

### 1. Launch an EC2 Instance
- AMI: Ubuntu 24.04 LTS
- Instance type: `t3.small` or `t3.medium` (2 vCPU helps `ffmpeg` muxing/MP3 conversion)
- Storage: 30 GB+ gp3 EBS volume
- Security group inbound rules: `22` (SSH, your IP), `80` (HTTP), `443` (HTTPS)

### 2. Install Docker & Nginx
```bash
sudo apt-get update
sudo apt-get install -y docker.io docker-compose-v2 nginx certbot python3-certbot-nginx
sudo usermod -aG docker $USER
newgrp docker
```

### 3. Deploy the App
```bash
git clone <your-repo-url> /opt/pullout
cd /opt/pullout
cp .env.example .env
docker compose up -d --build
```

Verify health:
```bash
curl http://127.0.0.1:8000/api/health
```

### 4. Configure Nginx & Free HTTPS (Let's Encrypt)
```bash
sudo cp deploy/nginx.conf /etc/nginx/sites-available/pullout
sudo sed -i 's/pullout.eryzalabs.cloud/YOUR_REAL_DOMAIN/g' /etc/nginx/sites-available/pullout
sudo ln -sf /etc/nginx/sites-available/pullout /etc/nginx/sites-enabled/pullout
sudo rm -f /etc/nginx/sites-enabled/default
sudo nginx -t && sudo systemctl reload nginx
sudo certbot --nginx -d YOUR_REAL_DOMAIN
```

> Important: `deploy/nginx.conf` disables proxy buffering on `/api/jobs/*/events` so Server-Sent Events (SSE) progress bars update in real time.

## Option B: AWS Lightsail / ECS Fargate / App Runner
- Push the Docker image built from `Dockerfile` to **Amazon ECR**.
- Set `PORT=8000` and configure the health check path to `/api/health`.
- Keep **1 container worker** (`--workers 1`) unless you move job state to Redis/S3, because active download job metadata is stored in memory.
- If using an Application Load Balancer (ALB), increase the idle timeout to `300` seconds for large file downloads.

## Keeping `yt-dlp` Up to Date
Sites frequently update their players. Rebuild weekly (or run a cron job on EC2):
```bash
cd /opt/pullout
docker compose exec pullout pip install -U "yt-dlp[default]"
docker compose restart pullout
```

## Notes for AWS Datacenter IPs
- **YouTube / Instagram / age-gated sites**: Datacenter IPs sometimes trigger sign-in or bot checks. You can either:
  1. Paste a Netscape `cookies.txt` in the UI's **Advanced options**, OR
  2. Mount a server-side `cookies.txt` in `docker-compose.yml` and set `COOKIES_FILE=/app/cookies.txt` in `.env`, OR
  3. Set `YTDLP_PROXY=http://user:pass@proxy-host:port` in `.env`.
- **SSRF Protection**: Leave `ALLOW_PRIVATE_NETWORKS=false` in production so the server blocks AWS instance metadata (`169.254.169.254`) and internal VPC addresses.
