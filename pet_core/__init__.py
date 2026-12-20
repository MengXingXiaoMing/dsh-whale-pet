"""whale-pet core: manifest, animation state machine, behaviour scheduler."""
from .config import DEFAULT_CONFIG, load_config, deep_merge
from .manifest import Manifest, Track
from .scheduler import BehaviourScheduler, SchedulerDecision
from .engine import PetEngine, FrameSnapshot

__all__ = [
    "DEFAULT_CONFIG",
    "load_config",
    "deep_merge",
    "Manifest",
    "Track",
    "BehaviourScheduler",
    "SchedulerDecision",
    "PetEngine",
    "FrameSnapshot",
]
