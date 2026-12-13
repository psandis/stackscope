provider "aws" {
  region = "eu-west-1"
}
provider "azurerm" {
}
provider "google" {
  region = "europe-north1"
}
resource "aws_s3_bucket" "files" {
  bucket = "demo-files"
}
resource "azurerm_storage_account" "logs" {
  name = "demologs"
}
resource "google_storage_bucket" "media" {
  name = "demo-media"
}
