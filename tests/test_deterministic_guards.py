import importlib.util
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import yaml


ROOT_DIR = Path(__file__).parents[1]
VA_SPEC = importlib.util.spec_from_file_location(
    "vault_automation", ROOT_DIR / "scripts" / "vault_automation.py"
)
va = importlib.util.module_from_spec(VA_SPEC)
assert VA_SPEC and VA_SPEC.loader
sys.modules[VA_SPEC.name] = va
VA_SPEC.loader.exec_module(va)

CW_SPEC = importlib.util.spec_from_file_location(
    "check_wikilinks", ROOT_DIR / "scripts" / "check_wikilinks.py"
)
cw = importlib.util.module_from_spec(CW_SPEC)
assert CW_SPEC and CW_SPEC.loader
sys.modules[CW_SPEC.name] = cw
CW_SPEC.loader.exec_module(cw)


class DeterministicVaultGuardsTests(unittest.TestCase):
    def setUp(self):
        self.tempdir = tempfile.TemporaryDirectory()
        self.root = Path(self.tempdir.name)
        self.vault = self.root / "vault"
        self.automation = self.root / "data" / "automation"
        for sub in ("npcs", "pcs", "locations", "notes", "sessions", "attachments"):
            (self.vault / sub).mkdir(parents=True)
        (self.automation / "proposals").mkdir(parents=True)
        self.patchers = [
            patch.object(va, "ROOT", self.root),
            patch.object(va, "VAULT", self.vault),
            patch.object(va, "AUTOMATION_DIR", self.automation),
            patch.object(va, "refresh_vault_rag_safely", return_value={"ok": True}),
        ]
        for p in self.patchers:
            p.start()

        # Seed a realistic mini-vault
        (self.vault / "locations" / "Forum of Arden Vul.md").write_text(
            "---\ntitle: Forum of Arden Vul\ntags:\n  - location\n---\n\n# Forum of Arden Vul\n\n## Notes\n\nSurface plaza.\n",
            encoding="utf-8",
        )
        (self.vault / "locations" / "Forum of Set.md").write_text(
            "---\ntitle: Forum of Set\ntags:\n  - location\naliases:\n  - Goblin Forum\n---\n\n# Forum of Set\n\n## Notes\n\nUnderground compound.\n",
            encoding="utf-8",
        )
        (self.vault / "locations" / "Gog's cave.md").write_text(
            "---\ntags:\n  - location\naliases:\n  - Cave of Gog\n---\n\n# Gog's cave\n\n## Notes\n\nGog lives here.\n",
            encoding="utf-8",
        )
        (self.vault / "npcs" / "Ptoh-Ristus.md").write_text(
            "---\ntags:\n  - npc\n---\n\n# Ptoh-Ristus\n\n## Notes\n\nAncient mummy.\n",
            encoding="utf-8",
        )
        (self.vault / "npcs" / "Ichthelon.md").write_text(
            "---\ntags:\n  - npc\n---\n\n# Ichthelon\n\n## Notes\n\nMummy high priest of Thoth.\n",
            encoding="utf-8",
        )
        (self.vault / "npcs" / "Lord Iskander Burdock.md").write_text(
            "---\ntags:\n  - npc\naliases:\n  - Lord Burdock\n---\n\n# Lord Iskander Burdock\n\n## Notes\n\nCurrent lord.\n",
            encoding="utf-8",
        )
        (self.vault / "npcs" / "Lord Burdock.md").write_text(
            "---\ntags:\n  - npc\n  - redirect\nredirect_to: vault/npcs/Lord Iskander Burdock.md\nstatus: redirect\n---\n\n# Lord Burdock\n\nRedirect.\n",
            encoding="utf-8",
        )
        (self.vault / "pcs" / "Ioannes Grammatikos Byzantios.md").write_text(
            "---\ntags:\n  - pc\naliases:\n  - Ioannes\n---\n\n# Ioannes Grammatikos Byzantios\n\n## Notes\n\nCleric.\n",
            encoding="utf-8",
        )
        (self.vault / "notes" / "Discord Summary 2026-W22.md").write_text(
            "---\ntitle: Discord Summary 2026-W22\n---\n\n# Discord Summary 2026-W22\n\n"
            "**Lore & Discoveries**\n- Real lore about Ptoh-Ristus.\n\n"
            "**Tactical Planning**\n- Plan to raid Forum of Set.\n\n"
            "**Unresolved Threads**\n- Whether Gog's cave has another exit.\n",
            encoding="utf-8",
        )
        (self.vault / "attachments" / "map.png").write_bytes(b"\x89PNG")

    def tearDown(self):
        for p in reversed(self.patchers):
            p.stop()
        self.tempdir.cleanup()

    def test_alias_bullet_prefix_is_sanitized_to_valid_yaml(self):
        path = self.vault / "locations" / "Gog's cave.md"
        text = path.read_text(encoding="utf-8")
        new_text, changed, reason = va.apply_article_edit_to_text(
            text,
            {
                "addition_type": "add_alias",
                "target_section": "Frontmatter",
                "proposed_text": "- - Gog's Grotto",
            },
            article_path="vault/locations/Gog's cave.md",
        )
        self.assertTrue(changed, reason)
        self.assertNotIn("- - ", new_text)
        fm = yaml.safe_load(new_text.split("---\n")[1])
        self.assertIn("Gog's Grotto", fm["aliases"])
        self.assertTrue(all(isinstance(a, str) for a in fm["aliases"]))

    def test_alias_colliding_with_other_canonical_page_is_rejected(self):
        forum_text = (self.vault / "locations" / "Forum of Arden Vul.md").read_text(encoding="utf-8")
        _, changed, reason = va.apply_article_edit_to_text(
            forum_text,
            {
                "addition_type": "add_alias",
                "target_section": "Frontmatter",
                "proposed_text": "Forum of Set",
            },
            article_path="vault/locations/Forum of Arden Vul.md",
        )
        self.assertFalse(changed)
        self.assertIn("collides", reason)

        # Also reject colliding with another page's existing alias
        _, changed2, reason2 = va.apply_article_edit_to_text(
            forum_text,
            {
                "addition_type": "add_alias",
                "target_section": "Frontmatter",
                "proposed_text": "Goblin Forum",
            },
            article_path="vault/locations/Forum of Arden Vul.md",
        )
        self.assertFalse(changed2)
        self.assertIn("already belongs", reason2)

        # Also reject via metadata lane (Ptoh-Ristus -> Ichthelon)
        ptoh_text = (self.vault / "npcs" / "Ptoh-Ristus.md").read_text(encoding="utf-8")
        _, changed3, reason3 = va.add_frontmatter_list_item(
            ptoh_text,
            "aliases",
            "Ichthelon",
            article_path="vault/npcs/Ptoh-Ristus.md",
        )
        self.assertFalse(changed3)
        self.assertIn("collides", reason3)

    def test_yaml_special_alias_is_safely_quoted(self):
        ptoh_text = (self.vault / "npcs" / "Ptoh-Ristus.md").read_text(encoding="utf-8")
        new_text, changed, reason = va.add_frontmatter_list_item(
            ptoh_text,
            "aliases",
            "Gnaeus: Founder of the Halls",
            article_path="vault/npcs/Ptoh-Ristus.md",
        )
        self.assertTrue(changed, reason)
        fm = yaml.safe_load(new_text.split("---\n")[1])
        self.assertIn("Gnaeus: Founder of the Halls", fm["aliases"])

    def test_redirect_pages_are_excluded_from_edits_and_walk(self):
        redir_text = (self.vault / "npcs" / "Lord Burdock.md").read_text(encoding="utf-8")
        _, changed_art, reason_art = va.apply_article_edit_to_text(
            redir_text,
            {
                "addition_type": "add_alias",
                "target_section": "Frontmatter",
                "proposed_text": "Iskander Basileon",
            },
            article_path="vault/npcs/Lord Burdock.md",
        )
        self.assertFalse(changed_art)
        self.assertIn("redirect", reason_art)

        _, changed_meta, reason_meta = va.add_frontmatter_list_item(
            redir_text, "aliases", "Iskander Basileon", article_path="vault/npcs/Lord Burdock.md"
        )
        self.assertFalse(changed_meta)
        self.assertIn("redirect", reason_meta)

        eligible = va.vault_walk_eligible_articles()
        self.assertIn("vault/npcs/Lord Iskander Burdock.md", eligible)
        self.assertNotIn("vault/npcs/Lord Burdock.md", eligible)

    def test_wikilink_validation_rejects_broken_paths_bare_links_and_garbled_spaces(self):
        ptoh_text = (self.vault / "npcs" / "Ptoh-Ristus.md").read_text(encoding="utf-8")
        bad_bullets = [
            "- Bad subfolder path ([[notes/SD/Discord Summary 2026-W22.md|W22]]).",
            "- Wrong folder for PC [[npcs/Ioannes Grammatikos Byzantios.md|Ioannes]].",
            "- Missing bare link [[Alexis]] was mentioned.",
            "- Unbalanced [[notes/Discord Summary 2026-W22.md link.",
            "- Garbled spaces [[notes/Discord Summary 2026-W22.md|Discord Summary 20            6-W22]].",
        ]
        for bullet in bad_bullets:
            _, changed, _ = va.apply_article_edit_to_text(
                ptoh_text,
                {
                    "addition_type": "append_bullet_to_section",
                    "target_section": "Notes",
                    "proposed_text": bullet,
                },
                article_path="vault/npcs/Ptoh-Ristus.md",
            )
            self.assertFalse(changed, f"Should have rejected: {bullet}")

        # Valid path, valid alias bare link, and currency should all pass
        good_bullet = (
            "Paid $500 to [[Ioannes]] and logged in "
            "[[notes/Discord Summary 2026-W22.md#Lore|W22]] alongside [[Forum of Set]]."
        )
        new_text, changed, reason = va.apply_article_edit_to_text(
            ptoh_text,
            {
                "addition_type": "append_bullet_to_section",
                "target_section": "Notes",
                "proposed_text": good_bullet,
            },
            article_path="vault/npcs/Ptoh-Ristus.md",
        )
        self.assertTrue(changed, reason)
        # Also verifies automatic '- ' bullet prefix normalization
        self.assertIn("\n- Paid $500 to [[Ioannes]]", new_text)

    def test_latex_math_artifacts_rejected_but_currency_allowed(self):
        self.assertTrue(va.has_latex_math_artifact("Sodality of the $Fist$"))
        self.assertTrue(va.has_latex_math_artifact(r"Bone Ring of $\text{Jagri-Naz}$"))
        self.assertFalse(va.has_latex_math_artifact("Paid $500 and $15,000 for resurrection."))
        self.assertFalse(va.has_latex_math_artifact("Costs $10–$50 per book."))

        ptoh_text = (self.vault / "npcs" / "Ptoh-Ristus.md").read_text(encoding="utf-8")
        _, changed, reason = va.apply_article_edit_to_text(
            ptoh_text,
            {
                "addition_type": "append_bullet_to_section",
                "target_section": "Notes",
                "proposed_text": r"- Studied *The Case for $\text{Action}$*.",
            },
            article_path="vault/npcs/Ptoh-Ristus.md",
        )
        self.assertFalse(changed)
        self.assertIn("LaTeX", reason)

    def test_ooc_planning_sections_and_claims_are_filtered(self):
        summary = (self.vault / "notes" / "Discord Summary 2026-W22.md").read_text(encoding="utf-8")
        cleaned = va.strip_ooc_planning_sections(summary)
        self.assertIn("Real lore about Ptoh-Ristus.", cleaned)
        self.assertNotIn("Plan to raid Forum of Set.", cleaned)
        self.assertNotIn("Whether Gog's cave has another exit.", cleaned)

        ptoh_text = (self.vault / "npcs" / "Ptoh-Ristus.md").read_text(encoding="utf-8")
        # Rejected when sourced solely from Tactical Planning
        _, changed_src, reason_src = va.apply_article_edit_to_text(
            ptoh_text,
            {
                "addition_type": "append_bullet_to_section",
                "target_section": "Notes",
                "proposed_text": "- Located below the well.",
                "sources": [{"path": "vault/notes/Discord Summary 2026-W22.md", "section": "Tactical Planning"}],
            },
            article_path="vault/npcs/Ptoh-Ristus.md",
        )
        self.assertFalse(changed_src)
        self.assertIn("OOC", reason_src)

        # Rejected when phrasing is an OOC planning claim
        _, changed_claim, reason_claim = va.apply_article_edit_to_text(
            ptoh_text,
            {
                "addition_type": "append_bullet_to_section",
                "target_section": "Notes",
                "proposed_text": "- The company plans to converge at the tomb next session.",
                "sources": [{"path": "vault/notes/Discord Summary 2026-W22.md", "section": "Lore & Discoveries"}],
            },
            article_path="vault/npcs/Ptoh-Ristus.md",
        )
        self.assertFalse(changed_claim)
        self.assertIn("OOC", reason_claim)

    def test_check_wikilinks_expands_directories_and_handles_anchors_and_assets(self):
        doc = self.vault / "npcs" / "LinkTest.md"
        doc.write_text(
            "- Good: [[pcs/Ioannes Grammatikos Byzantios.md#Notes|Ioannes]]\n"
            "- Good asset: ![[attachments/map.png]]\n"
            "- Bad path: [[notes/SD/Discord Summary 2026-W22.md|W22]]\n",
            encoding="utf-8",
        )
        with patch.object(cw, "VAULT", self.vault):
            expanded = cw.expand_paths([str(self.vault)])
            self.assertIn(doc, expanded)
            idx = cw.build_index(self.vault)
            unbalanced, missing = cw.check_file(doc, idx, self.vault)
            self.assertEqual(unbalanced, [])
            self.assertEqual(missing, [(3, "notes/SD/Discord Summary 2026-W22.md")])


if __name__ == "__main__":
    unittest.main()
