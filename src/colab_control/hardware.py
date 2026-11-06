"""Colab CLI hardware catalog. Labels are descriptions, not quota guarantees.

Upstream maps the RTX PRO 6000 Blackwell Server Edition to --gpu G4.
"""
GPU_OPTIONS = [
    ("CPU", "CPU"),
    ("T4", "T4"),
    ("L4", "L4"),
    ("A100", "A100"),
    ("G4", "G4"),
    ("H100", "H100"),
    ("TPU v5e1", "TPU:v5e1"),
    ("TPU v6e1", "TPU:v6e1"),
]
ACCELERATORS = frozenset(v for _,v in GPU_OPTIONS)
LABELS = {v: label for label,v in GPU_OPTIONS}


# The official CLI ignores --high-mem for these fixed-shape runtimes.
FIXED_MEMORY_ACCELERATORS = frozenset({'L4', 'TPU:v5e1', 'TPU:v6e1'})


def cli_accelerator_args(accelerator: str, high_ram: bool = False) -> list[str]:
    if accelerator not in ACCELERATORS:
        raise ValueError(f"Unknown accelerator: {accelerator}")
    if type(high_ram) is not bool:
        raise ValueError("high_ram must be a boolean")
    if high_ram and accelerator in FIXED_MEMORY_ACCELERATORS:
        raise ValueError(f"{accelerator} 的内存规格固定，无法启用 High-RAM")
    if accelerator == "CPU":
        args = []
    elif accelerator.startswith("TPU:"):
        args = ["--tpu", accelerator.split(":", 1)[1]]
    else:
        args = ["--gpu", accelerator]
    if high_ram:
        args.append("--high-mem")
    return args


def hardware_label(hardware: str) -> str:
    """Show the official short code in the session list and details."""
    return hardware
