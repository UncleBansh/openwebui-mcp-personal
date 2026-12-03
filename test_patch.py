import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

HERE = Path(__file__).parent
FIXTURE = """<script lang="ts">
    import Account from './Settings/Account.svelte';
    $: personalSettingGroups = {
        personalization: $i18n.t('Preferences'),
    };
    $: allSettings = [
        {
            id: 'personalization',
            title: $i18n.t('Personalization')
        }
    ];
</script>
{#if tabId === 'general'}
{:else if tabId === 'personalization'}
{/if}
{#if selectedTab === 'general'}
{:else if selectedTab === 'personalization'}
{/if}
"""

class PatchTest(unittest.TestCase):
    def test_patch(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            modal = root / 'src/lib/components/chat/SettingsModal.svelte'
            (modal.parent / 'Settings').mkdir(parents=True)
            modal.write_text(FIXTURE)
            for locale in ('en-US', 'ru-RU'):
                f = root / 'src/lib/i18n/locales' / locale / 'translation.json'
                f.parent.mkdir(parents=True)
                f.write_text('{"existing":"value"}')
            cmd = [sys.executable, str(HERE/'patch_frontend.py'), str(root)]
            result = subprocess.run(cmd, capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            patched = modal.read_text()
            for anchor in ("id: 'personal_mcp'", "tabId === 'personal_mcp'", "selectedTab === 'personal_mcp'", '<PersonalMcpCredentials />', "personal_mcp: $i18n.t('Services')"):
                self.assertIn(anchor, patched)
            self.assertTrue((modal.parent/'Settings/PersonalMcpCredentials.svelte').is_file())
            self.assertEqual(json.loads(f.read_text())['existing'], 'value')
            result = subprocess.run(cmd, capture_output=True, text=True)
            self.assertNotEqual(result.returncode, 0)
            self.assertEqual(modal.read_text(), patched)
            modal.write_text(FIXTURE.replace("{:else if selectedTab === 'personalization'}", ''))
            before = modal.read_text()
            result = subprocess.run(cmd, capture_output=True, text=True)
            self.assertNotEqual(result.returncode, 0)
            self.assertEqual(modal.read_text(), before)

if __name__ == '__main__': unittest.main()
