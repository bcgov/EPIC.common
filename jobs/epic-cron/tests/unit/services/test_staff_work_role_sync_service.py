"""Unit tests for StaffWorkRoleSyncService role mapping."""
import pytest

from epic_cron.services.staff_work_role_sync_service import StaffWorkRoleSyncService


class TestMapTrackRoleToSubmitRole:
    """Tests for map_track_role_to_submit_role."""

    def test_responsible_epd_maps_to_team_lead(self):
        """Responsible EPD (role_id=1) is a team lead in submit."""
        assert StaffWorkRoleSyncService.map_track_role_to_submit_role(1) == "TEAM_LEAD"

    def test_team_lead_maps_to_team_lead(self):
        """Team lead (role_id=2) is a team lead in submit."""
        assert StaffWorkRoleSyncService.map_track_role_to_submit_role(2) == "TEAM_LEAD"

    @pytest.mark.parametrize("role_id", [0, 3, 4, 99])
    def test_other_roles_map_to_team_member(self, role_id):
        """Any other role maps to team member."""
        assert StaffWorkRoleSyncService.map_track_role_to_submit_role(role_id) == "TEAM_MEMBER"
