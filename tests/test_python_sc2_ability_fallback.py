from types import SimpleNamespace

import sub_module

from sc2.game_data import GameData, MissingAbilityData, UnknownAbilityId
from sc2.unit import UnitOrder


class FakeOrderProto:
    def __init__(self, ability_id: int):
        self.ability_id = ability_id
        self.progress = 0.0
        self.target_unit_tag = 0

    def HasField(self, _field: str) -> bool:
        return False


def test_game_data_keeps_unknown_ability_ids_available():
    proto = SimpleNamespace(
        ability_id=999999,
        remaps_to_ability_id=0,
        button_name="BalanceModUnknown",
        link_name="BalanceModUnknown",
        friendly_name="BalanceModUnknown",
    )
    game_data = GameData(SimpleNamespace(abilities=[proto], units=[], upgrades=[]))

    ability = game_data.abilities[999999]
    assert isinstance(ability.id, UnknownAbilityId)
    assert int(ability.id) == 999999
    assert ability.id.name == "UNKNOWN_999999"


def test_unit_order_from_proto_tolerates_missing_game_data_entry():
    game_data = GameData(SimpleNamespace(abilities=[], units=[], upgrades=[]))
    bot_object = SimpleNamespace(game_data=game_data)

    order = UnitOrder.from_proto(FakeOrderProto(4446), bot_object)

    assert isinstance(order.ability, MissingAbilityData)
    assert int(order.ability.exact_id) == 4446
