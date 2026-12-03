terraform {
  required_version = ">= 1.5"
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 5.0"
    }
    random = {
      source  = "hashicorp/random"
      version = "~> 3.6"
    }
    tls = {
      source  = "hashicorp/tls"
      version = "~> 4.0"
    }
  }
}

provider "aws" {
  region = var.aws_region
}

# --- Network: use the account's default VPC, no new networking to manage ----------------------

data "aws_vpc" "default" {
  default = true
}

data "aws_subnets" "default" {
  filter {
    name   = "vpc-id"
    values = [data.aws_vpc.default.id]
  }
}

data "aws_ami" "ubuntu" {
  most_recent = true
  owners      = ["099720109477"] # Canonical

  filter {
    name   = "name"
    values = ["ubuntu/images/hvm-ssd-gp3/ubuntu-noble-24.04-amd64-server-*"]
  }
  filter {
    name   = "virtualization-type"
    values = ["hvm"]
  }
}

# --- Security groups -----------------------------------------------------------------------------

resource "aws_security_group" "web" {
  name        = "learncode-web"
  description = "Inbound HTTP/HTTPS only -- no SSH, the instance is managed through SSM"
  vpc_id      = data.aws_vpc.default.id

  ingress {
    description = "HTTP"
    from_port   = 80
    to_port     = 80
    protocol    = "tcp"
    cidr_blocks = ["0.0.0.0/0"]
  }
  ingress {
    description = "HTTPS"
    from_port   = 443
    to_port     = 443
    protocol    = "tcp"
    cidr_blocks = ["0.0.0.0/0"]
  }
  egress {
    from_port   = 0
    to_port     = 0
    protocol    = "-1"
    cidr_blocks = ["0.0.0.0/0"]
  }

  tags = { Name = "learncode-web" }
}

resource "aws_security_group" "rds" {
  name        = "learncode-rds"
  description = "Postgres reachable only from the web security group"
  vpc_id      = data.aws_vpc.default.id

  ingress {
    description     = "Postgres from the app instance only"
    from_port       = 5432
    to_port         = 5432
    protocol        = "tcp"
    security_groups = [aws_security_group.web.id]
  }
  egress {
    from_port   = 0
    to_port     = 0
    protocol    = "-1"
    cidr_blocks = ["0.0.0.0/0"]
  }

  tags = { Name = "learncode-rds" }
}

# --- IAM role for the instance: SSM management + read access to the deploy bucket + parameters ---

data "aws_iam_policy_document" "ec2_assume" {
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["ec2.amazonaws.com"]
    }
  }
}

resource "aws_iam_role" "instance" {
  name               = "learncode-ec2-role"
  assume_role_policy = data.aws_iam_policy_document.ec2_assume.json
}

resource "aws_iam_role_policy_attachment" "ssm_core" {
  role       = aws_iam_role.instance.name
  policy_arn = "arn:aws:iam::aws:policy/AmazonSSMManagedInstanceCore"
}

data "aws_iam_policy_document" "instance_inline" {
  statement {
    sid       = "ReadParameters"
    actions   = ["ssm:GetParameter", "ssm:GetParameters", "ssm:GetParametersByPath"]
    resources = ["arn:aws:ssm:${var.aws_region}:*:parameter/learncode/*"]
  }
}

resource "aws_iam_role_policy" "instance_inline" {
  name   = "learncode-ec2-inline"
  role   = aws_iam_role.instance.id
  policy = data.aws_iam_policy_document.instance_inline.json
}

resource "aws_iam_instance_profile" "instance" {
  name = "learncode-ec2-profile"
  role = aws_iam_role.instance.name
}

# --- RDS Postgres, private, reachable only from the web security group ---------------------------

resource "random_password" "db" {
  length  = 32
  special = false # the password travels through a shell-quoted connection string; keep it alnum
}

resource "aws_db_subnet_group" "default" {
  name       = "learncode-db-subnets"
  subnet_ids = data.aws_subnets.default.ids
}

resource "aws_db_instance" "postgres" {
  identifier             = "learncode-db"
  engine                 = "postgres"
  engine_version         = "16"
  instance_class         = "db.t4g.micro"
  allocated_storage      = 20
  storage_type           = "gp3"
  db_name                = "learncode"
  username               = "learncode"
  password               = random_password.db.result
  db_subnet_group_name   = aws_db_subnet_group.default.name
  vpc_security_group_ids = [aws_security_group.rds.id]
  publicly_accessible    = false
  skip_final_snapshot    = true
  backup_retention_period = 3
}

# --- EC2 instance: Docker + Caddy + frontend + backend, deployed after boot via SSM ---------------

resource "aws_instance" "app" {
  ami                    = data.aws_ami.ubuntu.id
  instance_type          = var.instance_type
  subnet_id              = data.aws_subnets.default.ids[0]
  vpc_security_group_ids = [aws_security_group.web.id]
  iam_instance_profile   = aws_iam_instance_profile.instance.name

  # The AMI's 8GiB default filled up fast: each docker compose build leaves a layer cache behind
  # (nothing here prunes it automatically), and a handful of redeploys was enough to hit 97% used.
  # 30GiB is comfortable headroom rather than a tight fit that needs babysitting after every deploy.
  root_block_device {
    volume_size = 30
    volume_type = "gp3"
  }

  user_data = <<-EOF
    #!/bin/bash
    set -euxo pipefail
    # t3.micro has 1GiB RAM, which the frontend's Docker build (it bundles Monaco) can exceed on its
    # own; swap trades a slower one-off build for not needing a bigger (costlier) instance type.
    fallocate -l 2G /swapfile
    chmod 600 /swapfile
    mkswap /swapfile
    swapon /swapfile
    echo "/swapfile none swap sw 0 0" >> /etc/fstab
    apt-get update
    apt-get install -y ca-certificates curl gnupg unzip
    install -m 0755 -d /etc/apt/keyrings
    curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
    chmod a+r /etc/apt/keyrings/docker.asc
    echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/ubuntu $(. /etc/os-release && echo $VERSION_CODENAME) stable" > /etc/apt/sources.list.d/docker.list
    apt-get update
    apt-get install -y docker-ce docker-ce-cli containerd.io docker-compose-plugin
    systemctl enable --now docker
    curl -fsSL "https://awscli.amazonaws.com/awscli-exe-linux-$(uname -m).zip" -o /tmp/awscliv2.zip
    unzip -q /tmp/awscliv2.zip -d /tmp
    /tmp/aws/install
    git clone --depth 1 https://github.com/DemePS/LearnCode.git /opt/learncode
  EOF

  tags = { Name = "learncode-app" }

  depends_on = [aws_iam_role_policy.instance_inline]
}

resource "aws_eip" "app" {
  instance = aws_instance.app.id
  domain   = "vpc"
  tags     = { Name = "learncode-app" }
}

# --- Config and secrets ------------------------------------------------------------------------
# These six parameters under /learncode/* live in SSM Parameter Store but are deliberately NOT
# managed by this Terraform (the aws_ssm_parameter resource's Read calls ssm:DescribeParameters,
# which this account denies for a reason outside Terraform's control). They are instead written
# once with a plain `aws ssm put-parameter` call after apply, and from then on are the user's own
# to view, edit and rotate from the console (Systems Manager > Parameter Store) -- which was the
# whole point of choosing SSM over anything else.
