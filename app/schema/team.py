from app.schema.employee import EmployeeResponse
from uuid import UUID


# Un membre de l'équipe dans l'admin panel, avec toutes ses maisons
class TeamMember(EmployeeResponse):
    extra_site_ids: list[UUID]
    # Faux pour un manager : son compte et son taux ne se changent pas ici
    can_edit: bool
