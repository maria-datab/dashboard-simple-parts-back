from routes.compute_debug import bp as compute_debug_bp
from routes.core import bp as core_bp
from routes.export import bp as export_bp
from routes.inspect import bp as inspect_bp
from routes.scan import bp as scan_bp


def register_blueprints(app):
    """Register all route blueprints (one line per feature for strip/merge)."""
    app.register_blueprint(core_bp)
    app.register_blueprint(compute_debug_bp)
    app.register_blueprint(inspect_bp)
    app.register_blueprint(scan_bp)
    app.register_blueprint(export_bp)
