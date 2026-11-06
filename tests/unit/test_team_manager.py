from __future__ import annotations

from teams.team_manager import TeamManager, UserRole


def test_team_manager_returns_none_for_unknown_team_and_member() -> None:
    manager = TeamManager()
    assert manager.get_team("missing") is None

    team = manager.create_team("research", "creator")
    assert team.get_member("missing") is None
    assert team.strategies == []


def test_team_manager_types_and_tracks_membership() -> None:
    manager = TeamManager()
    team = manager.create_team("research", "creator")
    member = team.add_member("trader-1", "Trader", "trader@example.test", UserRole.TRADER)

    assert manager.get_team(team.team_id) is team
    assert team.get_member(member.user_id) is member
