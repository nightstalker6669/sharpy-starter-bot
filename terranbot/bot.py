from typing import List, Optional

import sub_module  # Important, keep Sharpy submodule imports working.

from sharpy.knowledges import KnowledgeBot
from sharpy.managers import ManagerBase
from sharpy.managers.extensions import BuildDetector
from sharpy.plans import BuildOrder

from terranbot.builds import TerranBuildRegistry
from terranbot.intel import AdaptiveTerranIntelManager
from terranbot.layout import TerranLayoutManager
from terranbot.memory import TerranMemoryManager


class TerranBot(KnowledgeBot):
    def __init__(self):
        super().__init__("Adaptive Terran")
        self.layout_manager = TerranLayoutManager()
        self.memory_manager = TerranMemoryManager()
        self.intel_manager = AdaptiveTerranIntelManager()

    def configure_managers(self) -> Optional[List[ManagerBase]]:
        return [
            BuildDetector(),
            self.layout_manager,
            self.memory_manager,
            self.intel_manager,
        ]

    async def create_plan(self) -> BuildOrder:
        registry = TerranBuildRegistry(self.intel_manager, self.layout_manager)
        return registry.create_master_plan()
