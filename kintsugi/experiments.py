"""Experiment definitions — what fault to inject, where, and how hard."""
from dataclasses import dataclass
from enum import Enum


class ExperimentType(str, Enum):
    POD_KILL = "pod-kill"
    NETWORK_LATENCY = "network-latency"
    CPU_STRESS = "cpu-stress"
    NETWORK_PARTITION = "network-partition"


@dataclass
class ExperimentSpec:
    id: str
    type: ExperimentType
    target: str
    magnitude: float
    # meaning of magnitude depends on type:
    #   pod-kill            -> fraction of replicas killed (0-1)
    #   network-latency     -> injected delay in milliseconds
    #   cpu-stress          -> target CPU utilization percent (0-100)
    #   network-partition   -> ignored (full partition)
    duration_s: int = 60
    description: str = ""
