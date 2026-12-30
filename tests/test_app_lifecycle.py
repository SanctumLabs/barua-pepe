import app as app_module


def test_shutdown_hook_is_registered():
    assert app_module.on_teardown in app_module.app.router.on_shutdown


def test_startup_hook_is_registered():
    assert app_module.on_startup in app_module.app.router.on_startup
