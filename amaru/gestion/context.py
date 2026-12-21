from .presentation import account_label


def navigation(request):
    u=request.user
    return {'account_label': account_label(u), 'staff_access':u.is_authenticated and u.has_perm('gestion.view_client'), 'admin_access':u.is_authenticated and u.has_perm('auth.change_user')}
