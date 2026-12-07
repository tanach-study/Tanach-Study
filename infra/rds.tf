# The production database `studydata` (an encrypted gp3 Postgres 18 instance,
# `aws_db_instance.production`) and its security group. The original database
# (unencrypted, Postgres 16, gp2) predated Terraform and was imported; it was
# replaced on 2026-12-07 and deleted afterwards, leaving its final snapshot
# `studydata-final`.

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
# state was repointed to match.
# ---------------------------------------------------------------------------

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
