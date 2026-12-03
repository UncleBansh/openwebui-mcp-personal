#!/usr/bin/env python3
"""Add a native personal settings tab; fail if upstream anchors differ."""
import json
import re
import shutil
import sys
from pathlib import Path

root = Path(sys.argv[1])
source = Path(__file__).parent
modal = root / 'src/lib/components/chat/SettingsModal.svelte'
s = modal.read_text()

def replace(pattern, replacement):
    global s
    s, count = re.subn(pattern, lambda m: replacement(m), s, flags=re.M)
    if count != 1:
        raise SystemExit(f'Unsupported SettingsModal: expected one anchor, got {count}: {pattern}')

if 'PersonalMcpCredentials' in s:
    raise SystemExit('Frontend patch already present')
replace(r"^(\s*import Account from './Settings/Account\.svelte';)$", lambda m: m[0]+"\n\timport PersonalMcpCredentials from './Settings/PersonalMcpCredentials.svelte';")
replace(r"^(\s*personalization: \$i18n\.t\('Preferences'\),)$", lambda m: "\t\tpersonal_mcp: $i18n.t('Services'),\n"+m[0])
replace(r"^(\s*\{\s*\n\s*id: 'personalization',)", lambda m: "\n\t\t{\n\t\t\tid: 'personal_mcp',\n\t\t\ttitleKey: 'Personal MCP connections',\n\t\t\ttitle: $i18n.t('Personal MCP connections'),\n\t\t\tsearchPrefixes: []\n\t\t},"+m[0])
replace(r"\{:else if tabId === 'personalization'\}", lambda m: """{:else if tabId === 'personal_mcp'}
							<button type="button" role="tab" aria-controls="tab-personal-mcp"
								aria-selected={selectedTab === 'personal_mcp'} class={tabButtonClass(selectedTab === 'personal_mcp')}
								on:click={() => selectTab('personal_mcp')}>
								<SettingsAlt className="size-3.5" strokeWidth="2" />
								<span>{$i18n.t('Personal MCP connections')}</span>
							</button>
						{:else if tabId === 'personalization'}""")
replace(r"\{:else if selectedTab === 'personalization'\}", lambda m: "{:else if selectedTab === 'personal_mcp'}\n\t\t\t\t<PersonalMcpCredentials />\n\t\t\t"+m[0])
# All anchors must match before writing any files.
locales = root / 'src/lib/i18n/locales'
translations = {}
for lang, value in [('en-US', 'Personal MCP connections'), ('ru-RU', 'Мои MCP-подключения')]:
    file = locales / lang / 'translation.json'
    if not file.is_file():
        raise SystemExit(f'Locale not found: {file}')
    data = json.loads(file.read_text())
    data['Personal MCP connections'] = value
    translations[file] = json.dumps(data, ensure_ascii=False, indent='\t')+'\n'
for file, content in translations.items():
    file.write_text(content)
shutil.copyfile(source / 'PersonalMcpCredentials.svelte', modal.parent / 'Settings/PersonalMcpCredentials.svelte')
modal.write_text(s)
print('Personal MCP native settings tab applied successfully')
