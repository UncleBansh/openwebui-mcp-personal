<script lang="ts">
	import { getContext, onMount } from 'svelte';
	import type { Writable } from 'svelte/store';

	const i18n: Writable<any> = getContext('i18n');
	const ru = {
		title: 'Мои MCP-подключения', intro: 'Укажите персональные ключи для MCP-серверов, доступных вашей учётной записи. Сохранённые значения не отображаются. Пустые поля оставляют ранее сохранённые значения без изменений.',
		loading: 'Загрузка…', refresh: 'Обновить', empty: 'Нет доступных MCP с персональной авторизацией. Обратитесь к администратору.',
		saved: 'Настроено', missing: 'Требуется ключ', verified: 'MCP доступен', key: 'Новое значение', fieldSaved: 'Сохранено', fieldMissing: 'Не задано', progress: 'Заполнено',
		save: 'Сохранить', test: 'Проверить', remove: 'Удалить все значения', confirm: 'Удалить все ваши персональные значения для этого подключения?',
		enter: 'Введите хотя бы одно значение', done: 'Значения сохранены', deleted: 'Значения удалены', tools: 'Получено инструментов:',
		login: 'Сессия изменилась. Войдите заново или откройте настройки повторно.', network: 'Не удалось выполнить запрос.',
		forbidden: 'Доступ запрещён', unavailable: 'Подключение недоступно', changed: 'Подключение изменилось. Обновите список.',
		first: 'Сначала заполните все обязательные поля', upstream: 'MCP не ответил или ключ не принят', storage: 'Хранилище или TLS недоступны', timeout: 'Превышено время ожидания', invalid: 'Некорректное значение'
	};
	const en: typeof ru = {
		title: 'Personal MCP connections', intro: 'Enter your own API keys for MCP servers available to your account. Saved values are never displayed. Leave a field blank to keep its saved value.',
		loading: 'Loading…', refresh: 'Refresh', empty: 'No MCP connections with personal authentication are available. Contact your administrator.',
		saved: 'Configured', missing: 'Credentials required', verified: 'MCP reachable', key: 'New value', fieldSaved: 'Saved', fieldMissing: 'Not set', progress: 'Configured',
		save: 'Save', test: 'Test', remove: 'Delete all values', confirm: 'Delete all your personal values for this connection?',
		enter: 'Enter at least one value', done: 'Values saved', deleted: 'Values deleted', tools: 'Tools discovered:',
		login: 'Your session changed. Sign in again or reopen settings.', network: 'Request failed.',
		forbidden: 'Access denied', unavailable: 'Connection unavailable', changed: 'Connection changed. Refresh the list.',
		first: 'Fill all required fields first', upstream: 'MCP unavailable or key rejected', storage: 'Storage or TLS unavailable', timeout: 'Request timed out', invalid: 'Invalid value'
	};
	$: labels = String($i18n?.language ?? '').toLowerCase().startsWith('ru') ? ru : en;

	type CredentialField = { name: string; headers: string[]; configured: boolean };
	type Server = { id: string; name: string; endpoint: string; fingerprint: string; configured: boolean; fields: CredentialField[]; draft: Record<string,string>; verified: boolean; message: string; error: boolean };
	function emptyDraft(fields: CredentialField[]): Record<string,string> { return Object.fromEntries(fields.map(f => [f.name, ''])); }
	let rows: Server[] = [];
	let busy = false;
	let loading = true;
	let globalError = '';
	let sessionToken = '';
	let controller: AbortController;
	let destroyed = false;

	function errorMessage(status: number) {
		return ({ 400: labels.invalid, 401: labels.login, 403: labels.forbidden, 404: labels.unavailable, 409: labels.changed, 422: labels.invalid, 428: labels.first, 502: labels.upstream, 503: labels.storage, 504: labels.timeout } as Record<number,string>)[status] ?? `HTTP ${status}`;
	}
	async function api(path: string, method = 'GET', body?: object) {
		if (!sessionToken || localStorage.getItem('token') !== sessionToken) throw new Error(labels.login);
		let response: Response;
		try {
			response = await fetch('/api/v1/mcp-credentials/' + path, {
				method, credentials: 'omit', cache: 'no-store', redirect: 'error', signal: controller.signal,
				headers: { Authorization: `Bearer ${sessionToken}`, 'Content-Type': 'application/json' },
				...(body ? { body: JSON.stringify(body) } : {})
			});
		} catch { throw new Error(labels.network); }
		if (localStorage.getItem('token') !== sessionToken) throw new Error(labels.login);
		if (!response.ok) throw new Error(errorMessage(response.status));
		return response.json();
	}
	function message(e: unknown) { return e instanceof Error ? e.message : labels.network; }
	async function load() {
		if (busy) return;
		busy = true; loading = true; globalError = ''; rows = [];
		try {
			const result = await api('servers');
			if (!Array.isArray(result)) throw new Error(labels.network);
			if (!destroyed) rows = result.map(s => ({ ...s, draft: emptyDraft(s.fields), verified: false, message: '', error: false }));
		} catch (e) { if (!destroyed) globalError = message(e); }
		finally { busy = false; loading = false; }
	}
	async function action(row: Server, kind: 'save' | 'test' | 'remove') {
		if (busy) return;
		if (kind === 'remove' && !window.confirm(labels.confirm)) return;
		busy = true; row.error = false; row.message = labels.loading; rows = [...rows];
		const path = 'servers/' + encodeURIComponent(row.id);
		try {
			if (kind === 'save') {
				const values = Object.fromEntries(Object.entries(row.draft).filter(([, value]) => value.trim()));
				if (!Object.keys(values).length) throw new Error(labels.enter);
				const result = await api(path, 'PUT', { values, fingerprint: row.fingerprint });
				row.fields = result.fields; row.draft = emptyDraft(row.fields); row.configured = result.configured; row.verified = false; row.message = labels.done;
			} else if (kind === 'test') {
				row.verified = false;
				const result = await api(path + '/test', 'POST');
				if (result.ok !== true) throw new Error(labels.upstream);
				row.verified = true; row.message = `${labels.tools} ${result.tools}`;
			} else {
				await api(path, 'DELETE');
				row.fields = row.fields.map(f => ({ ...f, configured: false })); row.draft = emptyDraft(row.fields); row.configured = false; row.verified = false; row.message = labels.deleted;
			}
		} catch (e) { row.error = true; row.message = message(e); }
		finally { if (!destroyed) rows = [...rows]; busy = false; }
	}
	onMount(() => {
		sessionToken = localStorage.getItem('token') ?? '';
		controller = new AbortController();
		void load();
		return () => { destroyed = true; controller.abort(); rows = []; sessionToken = ''; };
	});
</script>

<section id="tab-personal-mcp" class="flex h-full min-h-0 flex-col gap-4 text-sm">
	<div class="flex shrink-0 items-start justify-between gap-3">
		<div class="min-w-0">
			<h2 class="font-medium">{labels.title}</h2>
			<p class="mt-1 text-xs opacity-70">{labels.intro}</p>
		</div>
		<button type="button" class="rounded-lg border border-current/20 px-3 py-1.5 text-xs hover:bg-black/5 dark:hover:bg-white/5 disabled:opacity-40" disabled={busy} on:click={load}>{labels.refresh}</button>
	</div>
	<div class="min-h-0 flex-1 overflow-y-auto pr-1" aria-busy={busy}>
		{#if loading}
			<p class="text-xs opacity-70" role="status">{labels.loading}</p>
		{:else if globalError}
			<p class="text-xs text-red-600 dark:text-red-400" role="alert">{globalError}</p>
		{:else if rows.length === 0}
			<p class="text-xs opacity-70">{labels.empty}</p>
		{/if}
		{#each rows as row (row.id)}
			{@const configuredCount = row.fields.filter(field => field.configured).length}
			<details name="personal-mcp-connections" class="group border-t border-current/15">
				<summary class="grid min-h-11 cursor-pointer list-none grid-cols-[minmax(0,1fr)_auto_auto] items-center gap-2 rounded-md px-2 py-1 hover:bg-black/5 dark:hover:bg-white/5 [&::-webkit-details-marker]:hidden">
					<span class="font-medium [overflow-wrap:anywhere]">{row.name}</span>
					<span class="text-xs {row.configured ? 'text-green-700 dark:text-green-400' : 'opacity-70'}" aria-live="polite">
						{#if row.verified}
							{labels.verified}
						{:else if row.configured}
							{labels.saved}
						{:else if configuredCount > 0}
							{labels.progress} {configuredCount}/{row.fields.length}
						{:else}
							{labels.missing}
						{/if}
					</span>
					<span aria-hidden="true" class="mx-1 size-1.5 rotate-45 border-b border-r group-open:rotate-[225deg]"></span>
				</summary>
				<div class="space-y-2 px-2 pb-3">
					<p class="text-xs opacity-70 [overflow-wrap:anywhere]">{row.endpoint}</p>
					{#each row.fields as field (field.name)}
						{@const useHeaderName = field.name === 'MCP_USER_KEY' && field.headers.length === 1}
						<label class="grid max-w-2xl grid-cols-[minmax(0,1fr)_minmax(0,2fr)] items-center gap-2 text-xs sm:grid-cols-[minmax(0,11rem)_minmax(0,1fr)]">
							<span class="min-w-0 space-y-0.5 [overflow-wrap:anywhere]">
								<span class="block font-medium">{useHeaderName ? field.headers[0] : field.name.replace(/^MCP_USER_/, '')}</span>
								{#if !useHeaderName}
									<span class="block opacity-70">{field.headers.join(', ')}</span>
								{/if}
								<span class="block {field.configured ? 'text-green-700 dark:text-green-400' : 'opacity-70'}">{field.configured ? labels.fieldSaved : labels.fieldMissing}</span>
							</span>
							<input type="password" autocomplete="new-password" spellcheck={false} maxlength={4096} disabled={busy} placeholder={labels.key} bind:value={row.draft[field.name]} class="min-w-0 w-full rounded-lg border border-current/20 bg-transparent px-3 py-1.5 text-sm focus:outline-2" />
						</label>
					{/each}
					<div class="flex flex-wrap gap-2">
						<button type="button" disabled={busy || !Object.values(row.draft).some(value => value.trim())} on:click={() => action(row, 'save')} class="rounded-lg bg-gray-900 px-3 py-1.5 text-xs text-white dark:bg-gray-100 dark:text-gray-900 disabled:opacity-40">{labels.save}</button>
						<button type="button" disabled={busy || !row.configured} on:click={() => action(row, 'test')} class="rounded-lg border border-current/20 px-3 py-1.5 text-xs hover:bg-black/5 dark:hover:bg-white/5 disabled:opacity-40">{labels.test}</button>
						<button type="button" disabled={busy || !row.fields.some(f => f.configured)} on:click={() => action(row, 'remove')} class="rounded-lg px-3 py-1.5 text-xs text-red-600 dark:text-red-400 hover:bg-red-500/5 disabled:opacity-40">{labels.remove}</button>
					</div>
					{#if row.message}
						<p class="text-xs break-words {row.error ? 'text-red-600 dark:text-red-400' : 'opacity-70'}" role="status">{row.message}</p>
					{/if}
				</div>
			</details>
		{/each}
	</div>
</section>
