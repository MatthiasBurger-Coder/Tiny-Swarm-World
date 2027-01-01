"""Bounded Classic product release policy, distinct from component updates."""
from typing import Annotated, Literal, Self
from pydantic import Field, SerializerFunctionWrapHandler, field_validator, model_serializer, model_validator

from tiny_swarm_world.domain.lifecycle.models import InstallationProfileIntent, Contract, Identifier, Revision, InstallationManifest, ProductIdentity, migrate_manifest_v1

# These immutable readers predate schema two. Transition grants come from policy.
SCHEMA_ONE_ONLY_REVISIONS = frozenset({
    '346f4a43dbdc43380e7bc703ab185bc06746965b',
    'b3de7fa16e24c5702d61f855851c6c3255871489',
})

SOURCE_RELEASE = '0.4.0'
TARGET_RELEASE = '0.5.0'
RC6_RELEASES = ('0.6.0', '0.6.1', '0.6.2', '0.6.3')
PRODUCT_UPGRADE_TARGETS = (TARGET_RELEASE, *RC6_RELEASES)
MIGRATIONS = ('protected-infra-v1', 'installation-product-v1')
RC6_MIGRATIONS = ('protected-infra-v1', 'physical-infra-layout-v1', 'installation-product-v1')


class ProductRelease(Contract):
    product: ProductIdentity
    package_version: str
    supported_manifest_schemas: tuple[Annotated[int, Field(strict=True, ge=1, le=2)], ...] = (1,)

    @model_serializer(mode='wrap')
    def legacy_serialization(self, handler: SerializerFunctionWrapHandler) -> dict[str, object]:
        result = handler(self)
        if self.supported_manifest_schemas == (1,):
            result.pop('supported_manifest_schemas', None)
        return result

    @field_validator('supported_manifest_schemas', mode='after')
    @classmethod
    def strict_schemas(cls, value: tuple[int, ...]) -> tuple[int, ...]:
        if not value or list(value) != sorted(set(value)):
            raise ValueError('Unsupported target manifest reader metadata.')
        return value

    @model_validator(mode='after')
    def pinned_reader(self) -> Self:
        if self.product.revision in SCHEMA_ONE_ONLY_REVISIONS and self.supported_manifest_schemas != (1,):
            raise ValueError('Pinned released readers support only manifest schema one.')
        return self


WSL_BETA_SOURCE = ProductRelease(
    product=ProductIdentity(release='0.6.3', revision='1780746861b9e09ed3abf4717ee63229a1819a15',
                            dependency_lock='sha256:ac9474784f50b87087e5e24a5a3163118aaf1f2845597d07f7dfa86eb713ff08'),
    package_version='0.6.3', supported_manifest_schemas=(1, 2))


NATIVE_SOURCE = ProductRelease(
    product=ProductIdentity(release='0.6.3', revision='a0b89db716e96b088a1d7405df738a92c02384aa',
                            dependency_lock='sha256:ac9474784f50b87087e5e24a5a3163118aaf1f2845597d07f7dfa86eb713ff08'),
    package_version='0.6.3', supported_manifest_schemas=(1, 2))


def successor_source(host: str) -> ProductRelease:
    return {'native-linux': NATIVE_SOURCE, 'wsl2': WSL_BETA_SOURCE}[host]


class Successors(Contract):
    """Historical pins and the grants for one installation platform."""
    source_revision: Revision
    target_revision: Revision
    host: Literal['native-linux', 'wsl2'] = 'wsl2'
    targets: tuple[ProductRelease, ...] = ()
    executable: tuple[str, ...] = ()

    def candidates(self, manifest: InstallationManifest) -> tuple[str, ...]:
        identity = manifest.product
        if identity.config_schema != 1:
            return ()
        if identity.revision == self.source_revision and identity.release == SOURCE_RELEASE:
            return (TARGET_RELEASE,)
        if (manifest.host == 'native-linux' and identity.revision == self.target_revision
                and identity.release in (TARGET_RELEASE, '0.2.0')):
            return RC6_RELEASES
        if manifest.host == self.host and identity == successor_source(self.host).product:
            return tuple(item.product.release for item in self.targets)
        return ()

    def preview(self, tag: str) -> ProductRelease | None:
        import re

        matches = [item for item in self.targets if item.product.release == tag]
        if not matches:
            return None
        target = matches[0]
        # The published package uses a canonical three-part version. A distinct
        # reviewed descendant can legitimately retain the source version.
        version = target.package_version
        if (not re.fullmatch(r'(?:0|[1-9][0-9]{0,8})(?:\.(?:0|[1-9][0-9]{0,8})){2}', version)
                or tuple(map(int, version.split('.'))) < tuple(map(int, successor_source(self.host).package_version.split('.')))):
            raise ValueError('Unsupported successor package version or downgrade.')
        if (len(matches) != 1 or tag in PRODUCT_UPGRADE_TARGETS or tag in {SOURCE_RELEASE, 'latest'}
                or not re.fullmatch(r'[a-z0-9][a-z0-9_-]*(?:\.[a-z0-9_-]+)*', tag)
                or target.product.revision in {self.source_revision, self.target_revision,
                                               WSL_BETA_SOURCE.product.revision, NATIVE_SOURCE.product.revision}
                or target.product.config_schema != 1 or 2 not in target.supported_manifest_schemas
                or sum(item.product.revision == target.product.revision for item in self.targets) != 1):
            raise ValueError('Invalid or ambiguous product successor policy.')
        return target

    def execution(self, tag: str) -> ProductRelease | None:
        target = self.preview(tag)
        if target is None or self.executable.count(target.product.revision) != 1:
            return None
        return target


class ProductConfigurationSource(Contract):
    kind: Literal['external-infra'] = 'external-infra'
    reference: Identifier
    policy: Literal['provider-memory-v1'] = 'provider-memory-v1'


class ProductPlan(Contract):
    source: ProductRelease
    target: ProductRelease
    manifest: InstallationManifest
    manifest_token: str | None
    adoption: bool
    configuration_changes: tuple[str, ...] = ()
    migrations: tuple[str, ...] = MIGRATIONS
    component_changes: tuple[str, ...] = ()
    resource_bytes: int = 2147483648
    configuration_source: ProductConfigurationSource | None = None
    profile_intent: InstallationProfileIntent | None = None

    @model_serializer(mode='wrap')
    def legacy_serialization(self, handler: SerializerFunctionWrapHandler) -> dict[str, object]:
        result = handler(self)
        if self.profile_intent is None:
            result.pop('profile_intent', None)
        return result

    @model_validator(mode='after')
    def coherent_profile_intent(self) -> Self:
        if self.manifest.schema_version not in self.target.supported_manifest_schemas:
            raise ValueError('Target reader cannot preserve the admitted manifest schema.')
        if self.profile_intent is not None:
            if 2 not in self.target.supported_manifest_schemas:
                raise ValueError('Target reader cannot preserve bound profile intent.')
            self.profile_intent.validate_manifest(self.manifest)
            if (self.profile_intent.operation_kind not in {'product-upgrade', 'recovery'}
                    or self.profile_intent.manifest_token != self.manifest_token
                    or self.profile_intent.product_target_revision != self.target.product.revision):
                raise ValueError('Product intent target differs from the admitted release.')
        return self

    def committed_manifest(self) -> InstallationManifest:
        original = migrate_manifest_v1(self.manifest) if 2 in self.target.supported_manifest_schemas else self.manifest
        return original.model_copy(update={'product': self.target.product})

    def preview(self) -> dict[str, object]:
        return {
            'status': 'preview',
            'product_changes': {'source': self.source.model_dump(mode='json'),
                                'target': self.target.model_dump(mode='json')},
            'dependency_changes': {'source_lock': self.source.product.dependency_lock,
                                   'target_lock': self.target.product.dependency_lock,
                                   'installation': 'new isolated environment, hash-locked requirements'},
            'configuration_changes': list(self.configuration_changes),
            'state_changes': list(self.migrations), 'component_changes': list(self.component_changes),
            'resolved_services': list(self.manifest.resolved_services), 'adoption_required': self.adoption,
            'required_free_bytes': self.resource_bytes,
            'configuration_source': (self.configuration_source.model_dump(mode='json')
                                     if self.configuration_source else None),
            'manifest_migration': 'v1-to-v2' if self.manifest.schema_version == 1 and 2 in self.target.supported_manifest_schemas else 'none',
            'service_exposure': self.manifest.effective_exposure(),
            'stack_ownership': {key: value.model_dump(mode='json') for key, value in self.manifest.effective_stack_ownership().items()},
            'recovery': 'resume pinned operation with --recover; no downgrade or data restore',
        }


class ProductCheckpoint(Contract):
    plan: ProductPlan
    stage: Literal['admitted', 'staging', 'staged', 'migrating', 'migrated', 'verifying', 'verified', 'switching', 'switched', 'committing', 'completed']
    service_identities: dict[str, str]


def admit_release_pair(source: ProductRelease, target: ProductRelease,
                       successors: Successors) -> None:
    successor = successors.preview(target.product.release)
    if successor is not None:
        if source != successor_source(successors.host) or target != successor:
            raise ValueError('Product successor differs from the reviewed transition.')
        return
    if target.product.release in RC6_RELEASES:
        if (source.product.release != TARGET_RELEASE or source.product.revision != successors.target_revision
                or source.package_version != '0.2.0' or target.package_version != target.product.release
                or target.product.revision == successors.target_revision
                or source.product.config_schema != 1 or target.product.config_schema != 1):
            raise ValueError('RC-6 requires the official prepared-Git RC-5 source and matching target package metadata.')
        return
    if (source.product.release != SOURCE_RELEASE or source.product.revision != successors.source_revision
            or source.package_version != '0.2.0' or target.product.release != TARGET_RELEASE
            or target.product.revision != successors.target_revision or target.package_version != '0.2.0'
            or source.product.config_schema != 1 or target.product.config_schema != 1):
        raise ValueError('Unsupported product transition; only official 0.4.0 to 0.5.0 is admitted. Downgrade is unsupported.')
    if source.product.revision == target.product.revision:
        raise ValueError('Product upgrade must change product revision.')
