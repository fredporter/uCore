"""Package Manager Implementation

Module-aware package management for uCore.
"""

import hashlib
import json
import logging
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional

from .models import DependencyInfo, PackageInfo, PackageOperationResult, PackageStatus

log = logging.getLogger("package_manager")


class PackageManager:
    """Manage uCore packages and modules"""

    def __init__(self, packages_dir: Optional[Path] = None):
        """Initialize package manager

        Args:
            packages_dir: Directory to store package metadata (default: backend/packages)
        """
        self.packages_dir = packages_dir or Path(__file__).parent.parent.parent / "packages"
        self.packages_dir.mkdir(parents=True, exist_ok=True)

        # Load installed packages
        self.installed_packages: Dict[str, PackageInfo] = {}
        self._load_installed_packages()

    def _load_installed_packages(self):
        """Load installed packages from disk"""
        metadata_file = self.packages_dir / "installed.json"

        if not metadata_file.exists():
            log.info("No installed packages found")
            return

        try:
            with open(metadata_file, "r") as f:
                data = json.load(f)

            for name, pkg_data in data.items():
                self.installed_packages[name] = PackageInfo(
                    name=pkg_data["name"],
                    version=pkg_data["version"],
                    status=PackageStatus(pkg_data["status"]),
                    description=pkg_data.get("description", ""),
                    author=pkg_data.get("author", ""),
                    dependencies=[
                        DependencyInfo(**d) for d in pkg_data.get("dependencies", [])
                    ],
                    installed_path=pkg_data.get("installed_path"),
                    last_updated=datetime.fromisoformat(pkg_data["last_updated"])
                    if pkg_data.get("last_updated") else None,
                    metadata=pkg_data.get("metadata", {}),
                    size_bytes=pkg_data.get("size_bytes", 0),
                    checksum=pkg_data.get("checksum"),
                )

            log.info(f"Loaded {len(self.installed_packages)} installed packages")
        except Exception as e:
            log.error(f"Failed to load installed packages: {e}")

    def _save_installed_packages(self):
        """Save installed packages to disk"""
        metadata_file = self.packages_dir / "installed.json"

        try:
            data = {
                name: pkg.to_dict()
                for name, pkg in self.installed_packages.items()
            }

            with open(metadata_file, "w") as f:
                json.dump(data, f, indent=2)

            log.info(f"Saved {len(self.installed_packages)} packages")
        except Exception as e:
            log.error(f"Failed to save installed packages: {e}")

    def _calculate_checksum(self, path: Path) -> str:
        """Calculate SHA256 checksum of a file"""
        sha256 = hashlib.sha256()
        with open(path, "rb") as f:
            for chunk in iter(lambda: f.read(4096), b""):
                sha256.update(chunk)
        return sha256.hexdigest()

    def list_packages(self) -> List[PackageInfo]:
        """List all installed packages"""
        return list(self.installed_packages.values())

    def get_package(self, name: str) -> Optional[PackageInfo]:
        """Get package information"""
        return self.installed_packages.get(name)

    def install_package(
        self,
        name: str,
        version: Optional[str] = None,
        force: bool = False,
    ) -> PackageOperationResult:
        """Install a package

        Args:
            name: Package name
            version: Specific version to install (default: latest)
            force: Force reinstallation

        Returns:
            PackageOperationResult with installation status
        """
        start_time = datetime.utcnow()

        try:
            # Check if package already exists
            if name in self.installed_packages and not force:
                existing = self.installed_packages[name]
                if existing.status == PackageStatus.INSTALLED:
                    return PackageOperationResult(
                        success=False,
                        package_name=name,
                        message=f"Package {name} is already installed (version {existing.version})",
                    )

            return PackageOperationResult(
                success=False, package_name=name,
                message="Application installation is unavailable until a verified artifact and real executor are configured. No package was installed.",
            )

        except Exception as e:
            log.error(f"Failed to install package {name}: {e}")
            duration = (datetime.utcnow() - start_time).total_seconds()

            return PackageOperationResult(
                success=False,
                package_name=name,
                message=f"Failed to install package {name}: {str(e)}",
                duration_seconds=duration,
            )

    def update_package(
        self,
        name: str,
        force: bool = False,
    ) -> PackageOperationResult:
        """Update a package

        Args:
            name: Package name
            force: Force update even if already latest

        Returns:
            PackageOperationResult with update status
        """
        start_time = datetime.utcnow()

        try:
            package = self.installed_packages.get(name)

            if not package:
                return PackageOperationResult(
                    success=False,
                    package_name=name,
                    message=f"Package {name} is not installed",
                )

            if package.status == PackageStatus.REMOVED:
                return PackageOperationResult(
                    success=False,
                    package_name=name,
                    message=f"Package {name} has been removed",
                )

            return PackageOperationResult(
                success=False, package_name=name,
                message="Application update requires a verified release artifact. No package files or version metadata were changed.",
            )

        except Exception as e:
            log.error(f"Failed to update package {name}: {e}")
            duration = (datetime.utcnow() - start_time).total_seconds()

            return PackageOperationResult(
                success=False,
                package_name=name,
                message=f"Failed to update package {name}: {str(e)}",
                duration_seconds=duration,
            )

    def remove_package(
        self,
        name: str,
        force: bool = False,
    ) -> PackageOperationResult:
        """Refuse removal; nothing on disk or in the record is changed.

        Removal has to preserve the owner's data and leave a receipt, which is a
        separate piece of work. Pretending to remove a package deleted its record and
        left the installed files behind, which is worse than refusing.
        """
        start_time = datetime.utcnow()

        package = self.installed_packages.get(name)
        if not package:
            return PackageOperationResult(
                success=False,
                package_name=name,
                message=f"Package {name} is not installed",
            )

        duration = (datetime.utcnow() - start_time).total_seconds()
        return PackageOperationResult(
            success=False,
            package_name=name,
            message=(
                "Removing a package requires a data-preserving removal step, which does "
                "not exist yet. No package files, metadata or status were changed."
            ),
            duration_seconds=duration,
        )

    def _tree_checksum(self, path: Path) -> str:
        """Checksum a file, or a directory as its sorted (path, size, digest) list."""
        if path.is_file():
            return self._calculate_checksum(path)
        lines: list[str] = []
        for item in sorted(path.rglob("*")):
            if item.is_file():
                relative = item.relative_to(path).as_posix()
                lines.append(f"{relative} {item.stat().st_size} {self._calculate_checksum(item)}")
        return hashlib.sha256("\n".join(lines).encode("utf-8")).hexdigest()

    def check_integrity(self, name: str) -> bool:
        """Verify the recorded checksum; without one, the answer is ``False``.

        ``True`` used to mean "a record exists", which told an operator nothing.
        """
        package = self.installed_packages.get(name)

        if not package or not package.installed_path or not package.checksum:
            return False

        path = Path(package.installed_path)
        if not path.exists():
            return False
        try:
            return self._tree_checksum(path) == package.checksum
        except OSError:
            return False

    def get_package_dependencies(self, name: str) -> List[DependencyInfo]:
        """Get package dependencies

        Args:
            name: Package name

        Returns:
            List of dependency information
        """
        package = self.installed_packages.get(name)
        return package.dependencies if package else []

    def get_all_dependencies(self) -> Dict[str, List[DependencyInfo]]:
        """Get all package dependencies

        Returns:
            Dictionary mapping package names to their dependencies
        """
        return {
            name: pkg.dependencies
            for name, pkg in self.installed_packages.items()
        }
