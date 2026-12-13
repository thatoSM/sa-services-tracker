output "website_url" {
  description = "Open this in a browser once the image is pushed and the server has started."
  value       = "http://${aws_eip.server.public_ip}"
}

output "ecr_repository_url" {
  description = "Where to push the Docker image."
  value       = aws_ecr_repository.app.repository_url
}

output "instance_id" {
  description = "Use this to open a shell with Session Manager."
  value       = aws_instance.server.id
}
