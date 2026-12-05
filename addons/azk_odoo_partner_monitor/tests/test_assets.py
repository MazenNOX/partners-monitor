from odoo.tests import TransactionCase, tagged


@tagged('post_install', '-at_install')
class TestAssets(TransactionCase):
    """Styles are compiled only when a page loads, so a broken style passes every other
    test. This compiles the backend styles, including the dashboard's, and fails on any error."""

    def test_backend_styles_compile(self):
        bundle = self.env['ir.qweb']._get_asset_bundle('web.assets_web', js=False)
        bundle.preprocess_css()
        self.assertEqual(bundle.css_errors, [])
