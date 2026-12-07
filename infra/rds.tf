# The production database `studydata` (an encrypted gp3 Postgres 18 instance,
# `aws_db_instance.production`), the retired original it replaced
# (`studydata_old`, to be deleted) and the security group. The security group and
# the original predate Terraform and were imported (applied 2026-12-06).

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

# The original production database, retired on 2026-12-07: the data was copied to
# `production` below and the two were swapped by renaming. Kept for a few days as
# the way back, then to be deleted (turn off deletion_protection first).
resource "aws_db_instance" "studydata_old" {
  identifier = "studydata-old"

  engine         = "postgres"
  engine_version = "16.13"
  instance_class = "db.t3.micro"
  license_model  = "postgresql-license"

  allocated_storage = 21
  storage_type      = "gp2"

  # Not encrypted, and RDS cannot encrypt an existing instance in place; that is
  # why `production` exists.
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

# ---------------------------------------------------------------------------
# The production database since 2026-12-07: encrypted, gp3 and 20 GB where the
# original was unencrypted, gp2 and 21 GB for about 30 MB of data (RDS can
# neither encrypt nor shrink an instance in place), on Postgres 18, the newest
# major on RDS (standard support to 2031; 16, the old one's, ends in 2029).
#
# It was created as `studydata-new`, the data was copied in with pg_dump and
# pg_restore, and then the instances were renamed with the RDS API (Terraform
# cannot rename in place: changing `identifier` replaces the instance) so that
# this one took the name `studydata` and with it the host name in DB_HOST. The
# `moved` blocks below repoint the state to match.
# ---------------------------------------------------------------------------

# Once this has been applied the moved blocks have done their job and can be
# deleted.
moved {
  from = aws_db_instance.studydata
  to   = aws_db_instance.studydata_old
}

moved {
  from = aws_db_instance.studydata_new
  to   = aws_db_instance.production
}

# The master password given at creation was a throwaway. It is ephemeral (never
# in state, plan or any file) and write-only, so nobody ever knew it; the
# migration then set the real one (the app's, from Parameter Store). Changing
# it later is done by RDS or by bumping password_wo_version, not here.
ephemeral "random_password" "production" {
  length  = 40
  special = false
}

resource "aws_db_instance" "production" {
  identifier = "studydata"

  engine         = "postgres"
  engine_version = "18.7"
  instance_class = var.db_instance_class

  # 20 GB is the smallest RDS allows for Postgres on gp3.
  allocated_storage = 20
  storage_type      = "gp3"
  storage_encrypted = true # the AWS-managed key aws/rds

  db_name             = "tsprod"
  username            = "samson"
  password_wo         = ephemeral.random_password.production.result
  password_wo_version = 1

  port                   = 5432
  availability_zone      = var.availability_zone
  multi_az               = false
  publicly_accessible    = false
  db_subnet_group_name   = "default"
  vpc_security_group_ids = [aws_security_group.data.id]

  parameter_group_name = "default.postgres18"
  option_group_name    = "default:postgres-18"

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

  deletion_protection       = true
  skip_final_snapshot       = false
  final_snapshot_identifier = "studydata-new-final"

  tags = {
    Name = "studydata"
  }

  lifecycle {
    prevent_destroy = true

    # engine_version: minor upgrades happen by themselves
    # (auto_minor_version_upgrade), so the number here only has to be a floor.
    ignore_changes = [engine_version]
  }
}
