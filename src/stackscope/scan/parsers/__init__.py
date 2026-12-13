"""One parser per source type. scan_config.json decides which files each one gets."""

from .docker_compose import scan_docker_compose
from .env_example import scan_env_example
from .github_actions import scan_github_actions
from .java import scan_java
from .kubernetes import scan_kubernetes
from .nginx import scan_nginx
from .package_json import scan_package_json
from .terraform import scan_terraform


PARSERS = {
    "docker_compose": scan_docker_compose,
    "package_json": scan_package_json,
    "github_actions": scan_github_actions,
    "terraform": scan_terraform,
    "nginx": scan_nginx,
    "kubernetes": scan_kubernetes,
    "env_example": scan_env_example,
    "java": scan_java,
}
