"""How components look: provider, name and icon."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
import base64


def component_provider(component) -> str:
    technology = (component.technology or "").lower()
    name = component.name.lower()
    if technology.startswith("aws") or name.startswith("aws"):
        return "aws"
    if technology.startswith(("google", "gcp")) or name.startswith(("google", "gcp")):
        return "gcp"
    if technology.startswith("azurerm") or technology.startswith("azure") or name.startswith("azure"):
        return "azure"
    return ""


def component_display_name(component) -> str:
    if component.type == "cloud":
        provider = component_provider(component)
        if provider == "aws":
            return "AWS Cloud"
        if provider == "gcp":
            return "GCP Cloud"
        if provider == "azure":
            return "Azure Cloud"
        return component.name

    technology = (component.technology or "").lower()
    provider = component_provider(component)
    if provider == "aws":
        if technology.startswith("aws_s3_bucket"):
            return "AWS S3 Bucket"
        if technology.startswith("aws_db_instance"):
            return "AWS RDS Instance"
        if technology.startswith("aws_lambda"):
            return "AWS Lambda"
        if technology.startswith("aws_ecs_service"):
            return "AWS ECS Service"
        if technology.startswith("aws_eks_cluster"):
            return "AWS EKS Cluster"
        if technology.startswith(("aws_lb", "aws_alb", "aws_elb")):
            return "AWS Load Balancer"
        if technology.startswith("aws_sqs_queue"):
            return "AWS SQS Queue"
        if technology.startswith("aws_sns_topic"):
            return "AWS SNS Topic"
        if technology.startswith("aws_dynamodb_table"):
            return "AWS DynamoDB Table"
        if technology.startswith("aws_elasticache"):
            return "AWS ElastiCache"
    if provider == "gcp":
        if "storage_bucket" in technology:
            return "GCP Storage Bucket"
        if "sql_database" in technology:
            return "GCP SQL Database"
        if technology.startswith("google_cloud_run_service"):
            return "GCP Cloud Run Service"
        if technology.startswith("google_compute_instance"):
            return "GCP Compute Instance"
        if technology.startswith("google_pubsub_topic"):
            return "GCP Pub/Sub Topic"
        if technology.startswith("google_container_cluster"):
            return "GCP GKE Cluster"
    if provider == "azure":
        if "storage_account" in technology:
            return "Azure Storage Account"
        if technology.startswith("azurerm_linux_function_app") or technology.startswith("azurerm_function_app"):
            return "Azure Function App"
        if technology.startswith("azurerm_kubernetes_cluster"):
            return "Azure AKS Cluster"
        if technology.startswith("azurerm_mssql_server"):
            return "Azure SQL Server"
        if technology.startswith("azurerm_servicebus"):
            return "Azure Service Bus"
    return component.name


@lru_cache(maxsize=1)
def _icon_assets() -> dict[str, str]:
    root = Path(__file__).resolve().parents[1] / "static" / "icons"
    assets: dict[str, str] = {}
    for path in root.rglob("*.svg"):
        assets[path.relative_to(root).as_posix()] = path.read_text(encoding="utf-8")
    return assets


def icon_data_uri(component) -> str | None:
    key = _icon_asset_key(component)
    if not key:
        return None
    svg = _icon_assets().get(key)
    if not svg:
        return None
    encoded = base64.b64encode(svg.encode("utf-8")).decode("ascii")
    return f"data:image/svg+xml;base64,{encoded}"


def _icon_asset_key(component) -> str | None:
    technology = (component.technology or "").lower()
    provider = component_provider(component)
    if provider == "aws":
        if component.type == "cloud":
            return "aws/cloud.svg"
        if technology.startswith("aws_s3_bucket"):
            return "aws/s3.svg"
        if technology.startswith("aws_db_instance"):
            return "aws/rds.svg"
        if technology.startswith("aws_elasticache"):
            return "aws/elasticache.svg"
    if provider == "gcp":
        if technology.startswith("google_storage") or "cloud_storage" in technology or "storage_bucket" in technology:
            return "gcp/cloud-storage.svg"
        if technology.startswith("google_sql") or "cloudsql" in technology or "cloud sql" in technology:
            return "gcp/cloud-sql.svg"
        if technology.startswith("google_cloud_run"):
            return "gcp/cloud-run.svg"
        if technology.startswith("google_container_cluster"):
            return "gcp/gke.svg"
    if provider == "azure":
        if technology.startswith("azurerm_storage_account"):
            return "azure/storage-account.svg"
        if technology.startswith("azurerm_function_app") or technology.startswith("azurerm_linux_function_app"):
            return "azure/function-app.svg"
        if technology.startswith("azurerm_kubernetes_cluster"):
            return "azure/kubernetes-services.svg"
        if technology.startswith("azurerm_mssql") or "azure sql" in technology:
            return "azure/azure-sql.svg"
    return None
