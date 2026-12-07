from colonist_rl.adapters.catanrl_v2 import seat_document
from colonist_rl.simulator import FourPlayerGame


def test_projection_hides_other_seats_cards_and_future_chance():
    env = FourPlayerGame()
    env.reset(seed=986120605)
    observation = env.observe()
    seat = observation.player_id
    rival = (seat + 1) % 4
    before = seat_document(env, observation)
    assert "seed" not in before["game"]
    assert "random_state" not in before
    assert "development_listdeck" not in before
    assert f"P{rival}_KNIGHT_IN_HAND" not in before["player_state"]

    # Swap two unseen cards between the deck and a rival hand.
    state = env.game.state
    first = state.development_listdeck[0]
    index = next(i for i, card in enumerate(state.development_listdeck) if card != first)
    second = state.development_listdeck[index]
    state.development_listdeck.pop(0)
    state.player_state[f"P{rival}_{first}_IN_HAND"] += 1
    env._observations.clear()
    left = seat_document(env, env.observe())
    state.development_listdeck[index - 1] = first
    state.player_state[f"P{rival}_{first}_IN_HAND"] -= 1
    state.player_state[f"P{rival}_{second}_IN_HAND"] += 1
    env._observations.clear()
    assert seat_document(env, env.observe()) == left


def test_projection_drops_empty_road_network_cache():
    env = FourPlayerGame()
    env.reset(seed=986120605)
    view = env.observe()
    seat = view.player_id
    state = env.game.state
    color = state.colors[seat]
    state.board.road_lengths[color] = 1
    state.player_state[f"P{seat}_LONGEST_ROAD_LENGTH"] = 1

    projected = seat_document(env, view)
    assert color.value not in projected["board"]["road_lengths"]
    assert projected["player_state"][f"P{seat}_LONGEST_ROAD_LENGTH"] == 0
    assert state.board.road_lengths[color] == 1


def test_robber_result_is_visible_only_to_the_two_parties():
    from catanatron.serialization import action_record_from_json

    env = FourPlayerGame()
    env.reset(seed=986120605)
    state = env.game.state
    thief, victim, bystander = [color.value for color in state.colors[:3]]
    payload = [[thief, "MOVE_ROBBER", [[0, 0, 0], victim]], "WOOD"]
    state.action_records.append(action_record_from_json(payload))

    from types import SimpleNamespace

    for seat, color in enumerate((thief, victim, bystander)):
        observation = SimpleNamespace(
            player_id=seat,
            development_cards_remaining=len(state.development_listdeck),
            context=SimpleNamespace(kind="PLAY_TURN"),
        )
        result = seat_document(env, observation)["action_records"][-1][1]
        assert result == ("WOOD" if color in (thief, victim) else None)


def test_evaluator_closes_one_worker_per_game(monkeypatch):
    from colonist_rl.adapters import catanrl_v2
    from colonist_rl.evaluation import evaluate_blocks

    workers = []

    class Worker:
        def __init__(self, env):
            self.closed = 0
            workers.append(self)

        def act(self, observation):
            return observation.legal_actions[0]

        def close(self):
            self.closed += 1

    monkeypatch.setattr(catanrl_v2, "CatanrlV2Worker", Worker)
    evaluate_blocks(
        board_seeds=[986120609],
        candidate="heuristic",
        opponent_lineup=(catanrl_v2.CATANRL_V2,) * 3,
        max_game_steps=8,
    )
    assert [worker.closed for worker in workers] == [1, 1, 1, 1]
