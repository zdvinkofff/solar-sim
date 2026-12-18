from typing import Dict, Any
from .config import settings

class FaultInjector:
    """
    Simulates various operational failures for the Solar PV system.
    """
    def __init__(self, mode: str = "none", factor: float = 1.0):
        """
        :param mode: 'none', 'shading', 'soiling', 'overheat', 'comm_timeout'
        :param factor: Severity of the fault (e.g., 0.5 for 50% reduction)
        """
        self.mode = mode
        self.factor = factor

    def apply(self, dc_power: float, ac_power: float) -> Dict[str, float]:
        """
        Applies the fault logic to the power outputs.
        """
        if self.mode == "none":
            return {"dc_power": dc_power, "ac_power": ac_power}
        
        if self.mode == "shading":
            # Shading reduces both DC and AC proportionally
            reduction = 1.0 - self.factor
            return {"dc_power": dc_power * reduction, "ac_power": ac_power * reduction}
        
        if self.mode == "soiling":
            # Soiling primarily affects DC generation
            reduction = 1.0 - self.factor
            return {"dc_power": dc_power * reduction, "ac_power": ac_power * reduction}
        
        if self.mode == "overheat":
            # Overheat causes inverter derating (AC power reduction)
            derating = 1.0 - self.factor
            return {"dc_power": dc_power, "ac_power": ac_power * derating}
        
        if self.mode == "comm_timeout":
            # This is handled at the transport layer, but we flag it here
            return {"dc_power": dc_power, "ac_power": ac_power, "comm_error": True}
        
        return {"dc_power": dc_power, "ac_power": ac_power}
