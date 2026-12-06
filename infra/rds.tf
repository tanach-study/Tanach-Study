# The production database and its security group. Both predate Terraform and
# were imported by the `import` blocks below, so every value here mirrors what
# was in the account at the time; a plan must show no change to them apart from
# the Project/ManagedBy tags. Once the import has been applied, the `import`
# blocks can be deleted.

import {
  to = aws_security_group.data
  id = "sg-08992369258d90df5"
}

import {
  to = aws_db_instance.studydata
  id = "studydata"
}

# The group's one ingress rule (Postgres from the app server) is its own
# resource, `rds_from_app` in ec2.tf. Do not add inline ingress or egress blocks
# here: they would fight with it, and the egress rule (all traffic out, the AWS
# default) is deliberately left as it is.
resource "aws_security_group" "data" {
  name        = "TS-Data"
  description = "Database SG"
  vpc_id      = data.aws_vpc.default.id

  tags = {
    Name = "TS-Data"
  }

  lifecycle {
    prevent_destroy = true
  }
}

resource "aws_db_instance" "studydata" {
  identifier = "studydata"

  engine         = "postgres"
  engine_version = "16.13"
  instance_class = "db.t3.micro"
  license_model  = "postgresql-license"

  allocated_storage = 21
  storage_type      = "gp2"

  # Not encrypted, and RDS cannot encrypt an existing instance in place. Moving
  # to an encrypted instance means a snapshot copy and a restore; do that as its
  # own change.
  storage_encrypted = false

  db_name  = "tsprod"
  username = "samson"
  # The password is deliberately not here: it lives in Parameter Store
  # (/tanach-study/prod/DB_PASSWORD) and must never reach Terraform state.

  port                   = 5432
  network_type           = "IPV4"
  availability_zone      = var.availability_zone
  multi_az               = false
  publicly_accessible    = false
  db_subnet_group_name   = "default"
  vpc_security_group_ids = [aws_security_group.data.id]

  parameter_group_name = "default.postgres16"
  option_group_name    = "default:postgres-16"
  ca_cert_identifier   = "rds-ca-rsa2048-g1"

  backup_retention_period = 7
  backup_window           = "07:39-08:09"
  maintenance_window      = "thu:03:54-thu:04:24"
  copy_tags_to_snapshot   = true

  auto_minor_version_upgrade          = true
  iam_database_authentication_enabled = false
  monitoring_interval                 = 0

  database_insights_mode                = "standard"
  performance_insights_enabled          = true
  performance_insights_retention_period = 7
  # The AWS-managed key aws/rds.
  performance_insights_kms_key_id = "arn:aws:kms:us-east-1:396299985109:key/7492e948-4423-492d-a522-c6e66ad970ed"

  deletion_protection       = true
  skip_final_snapshot       = false
  final_snapshot_identifier = "studydata-final"

  lifecycle {
    prevent_destroy = true

    # password: see above. engine_version: minor upgrades happen by themselves
    # (auto_minor_version_upgrade), so the number here only has to be a floor.
    ignore_changes = [password, engine_version]
  }
}
