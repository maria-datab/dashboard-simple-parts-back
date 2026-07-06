from routes.compute_debug import bp as compute_debug_bp
from routes.core import bp as core_bp


def register_blueprints(app):
    """Register tier-0 route blueprints."""
    app.register_blueprint(core_bp)
    app.register_blueprint(compute_debug_bp)
