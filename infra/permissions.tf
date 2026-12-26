locals {
  catalog          = yamldecode(file("${path.module}/../policies.yml"))
  selected         = [for group in local.config.services : local.catalog[group]]
  regional_reads   = distinct(flatten([for group in local.selected : try(group.read, [])]))
  global_reads     = distinct(flatten([for group in local.selected : try(group.global_read, [])]))
  inventory_reads  = setsubtract(local.regional_reads, ["apigateway:GET", "s3:GetBucketTagging"])
  evidence_regions = distinct(concat(local.config.aws.regions, length(local.global_reads) > 0 && local.config.aws.include_global ? ["us-east-1"] : []))
  api_paths        = ["/account", "/domainnames", "/restapis", "/restapis/*/resources", "/restapis/*/stages", "/restapis/*/stages/*", "/clientcertificates", "/vpclinks", "/apis", "/apis/*/routes", "/apis/*/stages", "/tags/*"]
  ses              = local.config.report
}

resource "aws_iam_role_policy" "scanner" {
  name = "inventory-and-evidence"
  role = aws_iam_role.scanner.id
  policy = jsonencode({ Version = "2012-10-17", Statement = concat(
    [
      { Effect = "Allow", Action = ["logs:CreateLogStream", "logs:PutLogEvents"], Resource = "${aws_cloudwatch_log_group.scanner.arn}:*" },
      { Effect = "Allow", Action = "cloudtrail:LookupEvents", Resource = "*",
      Condition = { StringEquals = { "aws:RequestedRegion" = local.evidence_regions } } },
      { Effect = "Allow", Action = "ses:SendEmail", Resource = "arn:aws:ses:${local.region}:${local.account}:identity/${local.ses.sender}",
      Condition = { StringEquals = { "ses:FromAddress" = local.ses.sender }, "ForAllValues:StringEquals" = { "ses:Recipients" = local.ses.recipients } } }
    ],
    length(local.inventory_reads) > 0 ? [{
      Effect    = "Allow", Action = local.inventory_reads, Resource = "*",
      Condition = { StringEquals = { "aws:RequestedRegion" = local.config.aws.regions } }
    }] : [],
    local.config.aws.include_global && length(local.global_reads) > 0 ? [{
      Effect    = "Allow", Action = local.global_reads, Resource = "*",
      Condition = { StringEquals = { "aws:RequestedRegion" = "us-east-1" } }
    }] : [],
    contains(local.config.services, "APIGateway") ? [{
      Effect   = "Allow", Action = "apigateway:GET",
      Resource = flatten([for region in local.config.aws.regions : [for path in local.api_paths : "arn:aws:apigateway:${region}::${path}"]])
    }] : [],
    contains(local.config.services, "S3") ? [{
      Effect    = "Allow", Action = "s3:GetBucketTagging", Resource = "arn:aws:s3:::*",
      Condition = { StringEquals = { "aws:ResourceAccount" = local.account, "aws:RequestedRegion" = local.config.aws.regions } }
    }] : []
  ) })
}
