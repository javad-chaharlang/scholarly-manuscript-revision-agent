"""Provider-independent core contracts."""
from ejris.core.skills import CORE_API_VERSION, SkillGovernance, SkillManifest, SkillPermissions, SkillRegistry

from ejris.core.providers import ModelProvider, MockProvider, ProviderCapabilities, ProviderError, ProviderResult

__all__ = ["CORE_API_VERSION", "SkillGovernance", "SkillManifest", "SkillPermissions", "SkillRegistry",
           "ModelProvider", "MockProvider", "ProviderCapabilities", "ProviderError", "ProviderResult"]

from ejris.core.domains import DomainCheck, DomainPack, DomainRegistry

__all__ += ['DomainCheck', 'DomainPack', 'DomainRegistry']

from ejris.core.workflows import WorkflowDefinition

__all__ += ['WorkflowDefinition']

from ejris.core.dependencies import TaskDependencyGraph

__all__ += ['TaskDependencyGraph']
