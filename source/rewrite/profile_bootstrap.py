"""Prepare this release's profile before starting account/catalog workers."""
from .account_runtime import AccountRuntime
from .profile_update import reset_on_update

def prepare_profile():
    return reset_on_update(AccountRuntime())
