# One small server that runs the website and its PostGIS database in Docker.
# This is the cheapest shape that works. Move to RDS and a load balancer later.

data "aws_vpc" "default" {
  default = true
}

data "aws_subnets" "default" {
  filter {
    name   = "vpc-id"
    values = [data.aws_vpc.default.id]
  }
}

# AWS publishes the id of the newest Amazon Linux 2023 image in this public parameter.
data "aws_ssm_parameter" "al2023" {
  name = "/aws/service/ami-amazon-linux-latest/al2023-ami-kernel-default-x86_64"
}

data "aws_caller_identity" "current" {}

# ---------- Docker image storage ----------

resource "aws_ecr_repository" "app" {
  name                 = "sa-services-tracker"
  image_tag_mutability = "MUTABLE"
  force_delete         = true # so "terraform destroy" works even when images are stored

  image_scanning_configuration {
    scan_on_push = true
  }
}

resource "aws_ecr_lifecycle_policy" "app" {
  repository = aws_ecr_repository.app.name
  policy = jsonencode({
    rules = [{
      rulePriority = 1
      description  = "Keep only the 5 newest images"
      selection = {
        tagStatus   = "any"
        countType   = "imageCountMoreThan"
        countNumber = 5
      }
      action = { type = "expire" }
    }]
  })
}

# ---------- Secrets ----------
# The database password is made by Terraform and stored encrypted in Parameter Store.
# The ESP token, the email key and a hosted database address are NOT created here. You add them
# yourself (see DEPLOY.md), so they never appear in any file in this repository.

resource "random_password" "db" {
  length  = 32
  special = false
}

resource "aws_ssm_parameter" "db_password" {
  name  = "/sa-tracker/db_password"
  type  = "SecureString"
  value = random_password.db.result
}

# Signs sign-in cookies and hashes IP addresses. Made once here, so it survives restarts.
resource "random_password" "secret_key" {
  length  = 48
  special = false
}

resource "aws_ssm_parameter" "secret_key" {
  name  = "/sa-tracker/secret_key"
  type  = "SecureString"
  value = random_password.secret_key.result
}

# ---------- Permissions for the server ----------

resource "aws_iam_role" "server" {
  name = "sa-tracker-server"
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Action    = "sts:AssumeRole"
      Principal = { Service = "ec2.amazonaws.com" }
    }]
  })
}

# Session Manager lets you open a shell from the AWS console. No SSH key and no open SSH port.
resource "aws_iam_role_policy_attachment" "session_manager" {
  role       = aws_iam_role.server.name
  policy_arn = "arn:aws:iam::aws:policy/AmazonSSMManagedInstanceCore"
}

resource "aws_iam_role_policy_attachment" "ecr_read" {
  role       = aws_iam_role.server.name
  policy_arn = "arn:aws:iam::aws:policy/AmazonEC2ContainerRegistryReadOnly"
}

resource "aws_iam_role_policy" "read_secrets" {
  name = "read-tracker-secrets"
  role = aws_iam_role.server.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect   = "Allow"
      Action   = ["ssm:GetParameter"]
      Resource = "arn:aws:ssm:${var.aws_region}:${data.aws_caller_identity.current.account_id}:parameter/sa-tracker/*"
    }]
  })
}

resource "aws_iam_instance_profile" "server" {
  name = "sa-tracker-server"
  role = aws_iam_role.server.name
}

# ---------- Network ----------

resource "aws_security_group" "web" {
  name        = "sa-tracker-web"
  description = "Website on port 80. No SSH."
  vpc_id      = data.aws_vpc.default.id

  ingress {
    description = "HTTP"
    from_port   = 80
    to_port     = 80
    protocol    = "tcp"
    cidr_blocks = [var.allowed_cidr]
  }

  egress {
    description = "Server may call out (ECR, Parameter Store, ESP, updates)"
    from_port   = 0
    to_port     = 0
    protocol    = "-1"
    cidr_blocks = ["0.0.0.0/0"]
  }
}

# ---------- The server ----------

resource "aws_instance" "server" {
  ami                    = data.aws_ssm_parameter.al2023.value
  instance_type          = var.instance_type
  subnet_id              = data.aws_subnets.default.ids[0]
  vpc_security_group_ids = [aws_security_group.web.id]
  iam_instance_profile   = aws_iam_instance_profile.server.name

  metadata_options {
    http_tokens = "required" # blocks a common credential-stealing trick
  }

  root_block_device {
    volume_size = 20
    volume_type = "gp3"
    encrypted   = true
  }

  user_data = templatefile("${path.module}/user_data.sh.tpl", {
    region   = var.aws_region
    registry = split("/", aws_ecr_repository.app.repository_url)[0]
    image    = "${aws_ecr_repository.app.repository_url}:latest"
  })
  user_data_replace_on_change = true

  tags = { Name = "sa-tracker" }
}

# A fixed public address, so the website address does not change when the server restarts.
resource "aws_eip" "server" {
  instance = aws_instance.server.id
  domain   = "vpc"
}

# ---------- Cost alert ----------

resource "aws_budgets_budget" "monthly" {
  count        = var.alert_email == "" ? 0 : 1
  name         = "sa-tracker-monthly"
  budget_type  = "COST"
  limit_amount = tostring(var.monthly_budget_usd)
  limit_unit   = "USD"
  time_unit    = "MONTHLY"

  notification {
    comparison_operator        = "GREATER_THAN"
    threshold                  = 100
    threshold_type             = "PERCENTAGE"
    notification_type          = "FORECASTED"
    subscriber_email_addresses = [var.alert_email]
  }
}
