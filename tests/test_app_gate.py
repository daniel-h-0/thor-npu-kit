"""The app off the Thor (the owner's direction of 2026-12-07): it asks the root service for nothing and starts nothing unless AYN's maker and model
say this is an AYN Thor. These read the source: the app's own behaviour on a phone needs a phone. Never contacts a device."""
import re
import unittest
from pathlib import Path

R = Path(__file__).resolve().parents[1]
APP = R / "app" / "java" / "thornpu" / "app"


def body(text, signature):
    """The body of the method whose declaration contains `signature`, braces matched."""
    at = text.index(signature)
    start = text.index("{", at)
    depth = 0
    for i in range(start, len(text)):
        depth += {"{": 1, "}": -1}.get(text[i], 0)
        if depth == 0:
            return text[start + 1:i]
    raise ValueError(signature)


def first_statement(text, signature):
    return body(text, signature).strip().split("\n", 1)[0].strip()


class AppGate(unittest.TestCase):
    def setUp(self):
        self.root = (APP / "Root.java").read_text(encoding="utf-8")
        self.main = (APP / "MainActivity.java").read_text(encoding="utf-8")

    def test_one_identity_for_scripts_and_app(self):
        sh = (R / "scripts" / "identity.sh").read_text(encoding="utf-8")
        maker, model = re.search(r'is_thor\(\) \{ \[ "\$1" = (\S+) \] && \[ "\$2" = "([^"]+)" \]; \}', sh).groups()
        java = (APP / "Device.java").read_text(encoding="utf-8")
        self.assertIn(f'MAKER = "{maker}"', java)
        self.assertIn(f'MODEL = "{model}"', java)
        self.assertIn("return MAKER.equals(maker) && MODEL.equals(model);", java)
        self.assertIn("return Device.isThor(Build.MANUFACTURER, Build.MODEL);", body(self.root, "static boolean onThor()"))

    def test_the_root_service_is_gated_in_one_place(self):
        self.assertEqual(first_statement(self.root, "static String run(String command)"), "if (!onThor()) {")
        self.assertEqual(first_statement(self.root, "static synchronized IBinder service()"), "if (!onThor()) {")
        # nothing else in the app reaches the service
        for f in APP.glob("*.java"):
            if f.name == "Root.java":
                continue
            text = f.read_text(encoding="utf-8")
            with self.subTest(file=f.name):
                self.assertNotIn("PServerBinder\"", text)
                self.assertNotIn(".transact(", text)
                self.assertNotIn("ServiceManager", text)

    def test_the_activity_starts_nothing_off_the_thor(self):
        self.assertIn("private final boolean thor = Root.onThor();", self.main)
        for signature in ("public String blocked(int kind)", "private void readStatus()", "public void saveScripts()", "public String qnnBlocked()"):
            with self.subTest(method=signature):
                self.assertEqual(first_statement(self.main, signature), "if (!thor) {")
        steps = body(self.main, "private void renderSteps()")
        self.assertIn("boolean ok = thor && rootOk() && running == null && !demoOn && !deviceBusy;", steps)
        self.assertIn("fallback.setVisibility(thor && statusRead && !rootOk()", steps)
        # every step button needs `ok` (and so the Thor), switch-on through `checked`
        self.assertIn("check.button.setEnabled(ok);", steps)
        self.assertIn("boolean checked = ok && ", steps)
        self.assertIn("on.button.setEnabled(checked && ", steps)
        self.assertIn("test.button.setEnabled(ok && ", steps)
        self.assertEqual(self.main.count("new SettingsView("), self.main.count(", thor);"))


if __name__ == "__main__":
    unittest.main()
