"""Unit tests for StaffWorkRoleSyncService role mapping."""
from unittest.mock import MagicMock, patch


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




class TestSyncStaffWorkRolesToSubmit:
    """Tests for sync_staff_work_roles_to_submit."""

    @staticmethod

    def _track_row(email, work_id, role_id):
        return {"id": 1, "work_id": work_id, "staff_id": 1, "role_id": role_id,
                "email": email, "role_name": "x"}

    def _run(self, track_rows, submit_rows, create_side_effect=None):
        """Run the sync with mocked track and submit sources."""
        path = "epic_cron.services.staff_work_role_sync_service"
        with patch(f"{path}.current_app", new=MagicMock()), \
                patch.object(StaffWorkRoleSyncService, "fetch_active_staff_work_roles",
                             return_value=track_rows), \
                patch(f"{path}.SubmitApiService") as api:
            api.get_staff_user_works.return_value = submit_rows
            api.create_or_update_staff_user_work.side_effect = create_side_effect
            result = StaffWorkRoleSyncService.sync_staff_work_roles_to_submit()
        return result, api

    def test_matching_pair_is_still_sent_to_submit(self):
        """A pair already matching in submit is re-sent so the Keycloak group is repaired."""
        track = [self._track_row("a@x.ca", 1, 1)]
        submit = [{"email": "a@x.ca", "work_id": 1, "role": "TEAM_LEAD", "is_active": True}]

        result, api = self._run(track, submit)

        api.create_or_update_staff_user_work.assert_called_once_with(
            email="a@x.ca", work_id=1, role="TEAM_LEAD")
        api.delete_staff_user_work.assert_not_called()
        assert result["synced"] == 1
        assert result["failed"] == 0

    def test_pair_missing_in_track_is_deleted(self):
        """A pair only present in submit is deactivated."""
        submit = [{"email": "b@x.ca", "work_id": 2, "role": "TEAM_MEMBER", "is_active": True}]

        result, api = self._run([], submit)

        api.create_or_update_staff_user_work.assert_not_called()
        api.delete_staff_user_work.assert_called_once_with(work_id=2, email="b@x.ca")
        assert result["deleted"] == 1

    def test_failed_sync_is_counted_and_does_not_stop_others(self):
        """One failing pair is counted as failed and the next pair still syncs."""
        track = [self._track_row("a@x.ca", 1, 3), self._track_row("c@x.ca", 3, 3)]

        result, api = self._run(track, [], create_side_effect=[RuntimeError("boom"), None])

        assert api.create_or_update_staff_user_work.call_count == 2
        assert result["synced"] == 1
        assert result["failed"] == 1

    def test_submit_fetch_error_returns_zero_counts(self):
        """If submit cannot be read, nothing is synced."""
        path = "epic_cron.services.staff_work_role_sync_service"
        with patch(f"{path}.current_app", new=MagicMock()), \
                patch.object(StaffWorkRoleSyncService, "fetch_active_staff_work_roles",
                             return_value=[self._track_row("a@x.ca", 1, 1)]), \
                patch(f"{path}.SubmitApiService") as api:
            api.get_staff_user_works.side_effect = RuntimeError("down")
            result = StaffWorkRoleSyncService.sync_staff_work_roles_to_submit()

        api.create_or_update_staff_user_work.assert_not_called()
        assert result["processed"] == 0

