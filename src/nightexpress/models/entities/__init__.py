"""Pure domain entities (dataclasses, no Qt)."""

from nightexpress.models.entities.board import (
    BoardDefinition,
    BoardFeature,
    ButtonInfo,
    FeatureKind,
    I2cInfo,
    LedInfo,
    SpiInfo,
    SupportStatus,
    UartInfo,
    UploadMethod,
    UploadMethodSupport,
)
from nightexpress.models.entities.chip import (
    BootloaderInfo,
    ChipDefinition,
    ChipPins,
    GpioPinChoice,
    I2cBusPins,
    I2cPinChoice,
    SpiBusPins,
    SpiPinChoice,
    chip_model_from_marking,
)
from nightexpress.models.entities.debug import (
    DebugLaunch,
    DebugState,
    DebugStop,
    Scope,
    StackFrame,
    Variable,
)
from nightexpress.models.entities.diagnostic import (
    BuildSummary,
    Diagnostic,
    DiagnosticLevel,
    MemoryUsage,
)
from nightexpress.models.entities.example import ExampleDefinition
from nightexpress.models.entities.gpio import is_valid_pin
from nightexpress.models.entities.operation import OperationState
from nightexpress.models.entities.ports import (
    DEFAULT_BAUD_RATE,
    AdapterKind,
    DfuDeviceInfo,
    ProbeInfo,
    SerialPortInfo,
    UploadTarget,
)
from nightexpress.models.entities.project import (
    BuildProfile,
    NewProjectRequest,
    ProjectConfig,
    RecentProject,
    project_name_error,
)
from nightexpress.models.entities.toolchain import ToolStatus
from nightexpress.models.entities.upload import UploadProgress, UploadStage

__all__ = [
    "DEFAULT_BAUD_RATE",
    "AdapterKind",
    "BoardDefinition",
    "BoardFeature",
    "BootloaderInfo",
    "BuildProfile",
    "BuildSummary",
    "ButtonInfo",
    "ChipDefinition",
    "ChipPins",
    "DebugLaunch",
    "DebugState",
    "DebugStop",
    "DfuDeviceInfo",
    "Diagnostic",
    "DiagnosticLevel",
    "ExampleDefinition",
    "FeatureKind",
    "GpioPinChoice",
    "I2cBusPins",
    "I2cInfo",
    "I2cPinChoice",
    "LedInfo",
    "MemoryUsage",
    "NewProjectRequest",
    "OperationState",
    "ProbeInfo",
    "ProjectConfig",
    "RecentProject",
    "Scope",
    "SerialPortInfo",
    "SpiBusPins",
    "SpiInfo",
    "SpiPinChoice",
    "StackFrame",
    "SupportStatus",
    "ToolStatus",
    "UartInfo",
    "UploadMethod",
    "UploadMethodSupport",
    "UploadProgress",
    "UploadStage",
    "UploadTarget",
    "Variable",
    "chip_model_from_marking",
    "is_valid_pin",
    "project_name_error",
]
