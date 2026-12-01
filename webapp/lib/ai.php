<?php
// Bring-your-own-key AI analysis (PHP). Mirrors webapp/ai.py.
// Claude uses the official SDK: run `composer require anthropic-ai/sdk` in webapp/.
declare(strict_types=1);

const SPX_DEFAULT_MODELS = ['anthropic' => 'claude-opus-5-5', 'openai' => 'gpt-5', 'gemini' => 'gemini-2.5-pro', 'compatible' => ''];

function spx_system_prompt(): string {
    $f = dirname(__DIR__, 2) . '/SPX-VIX-Bottom-Detection-Prompt.md';
    if (!is_file($f)) $f = dirname(__DIR__) . '/SPX-VIX-Bottom-Detection-Prompt.md';
    $spec = is_file($f) ? file_get_contents($f) : '';
    return $spec . "\n\n---\nYou are running inside a local dashboard. A deterministic rule engine has already "
        . "fetched Yahoo Finance data and computed the snapshot below. Use ONLY the numbers in the snapshot; "
        . "if something is missing, say so. Do not fabricate prices or economic-calendar events. "
        . "You may disagree with the engine's Level if the evidence warrants, but explain why.";
}

function spx_tidy($v) {  // round floats so the model quotes 7182.78, not 7182.7798
    if (is_float($v)) return round($v, abs($v) >= 10 ? 2 : 4);
    if (is_array($v)) return array_map('spx_tidy', $v);
    return $v;
}

function spx_user_prompt(array $snap, array $events, string $lang): string {
    unset($snap['sources'], $snap['chart'], $snap['term_structure']['history'], $snap['spx']['history']);
    $snap = spx_tidy($snap);
    $l = $lang === 'zh' ? 'Simplified Chinese (简体中文)' : 'English';
    $flags = JSON_UNESCAPED_UNICODE | JSON_PRETTY_PRINT;
    return "Rule-engine snapshot (JSON):\n```json\n" . json_encode($snap, $flags) . "\n```\n\n"
        . "Recent events (newest last):\n```json\n" . json_encode(array_slice($events, -10), $flags) . "\n```\n\n"
        . "Write the alert in the Mandatory Alert Output Format (section 9), in $l, using Markdown. "
        . "Start with Market Classification and Action Assessment.";
}

function spx_post_json(string $url, array $body, array $headers, int $timeout = 180): array {
    if (!function_exists('curl_init')) throw new RuntimeException('PHP curl extension is required for AI calls');
    $h = ['Content-Type: application/json'];
    foreach ($headers as $k => $v) $h[] = "$k: $v";
    $ch = curl_init($url);
    curl_setopt_array($ch, [CURLOPT_POST => true, CURLOPT_POSTFIELDS => json_encode($body), CURLOPT_HTTPHEADER => $h,
        CURLOPT_RETURNTRANSFER => true, CURLOPT_TIMEOUT => $timeout]);
    if (defined('CURLOPT_PROTOCOLS_STR')) {   // PHP 8.3+ / curl 7.85+
        curl_setopt($ch, CURLOPT_PROTOCOLS_STR, 'http,https');
        curl_setopt($ch, CURLOPT_REDIR_PROTOCOLS_STR, 'http,https');
    } else {
        curl_setopt($ch, CURLOPT_PROTOCOLS, CURLPROTO_HTTP | CURLPROTO_HTTPS);
        curl_setopt($ch, CURLOPT_REDIR_PROTOCOLS, CURLPROTO_HTTP | CURLPROTO_HTTPS);
    }
    $out = curl_exec($ch);
    $code = curl_getinfo($ch, CURLINFO_RESPONSE_CODE);
    if ($out === false) throw new RuntimeException('connection error: ' . curl_error($ch));
    if ($code >= 400) throw new RuntimeException("HTTP $code: " . substr((string)$out, 0, 500));
    return json_decode((string)$out, true) ?? [];
}

function spx_ai_anthropic(array $cfg, string $system, string $user): string {
    $autoload = dirname(__DIR__) . '/vendor/autoload.php';
    if (!is_file($autoload)) throw new RuntimeException('Claude 需要官方 SDK：在 webapp/ 目录运行 composer install（或 composer require anthropic-ai/sdk guzzlehttp/guzzle）');
    require_once $autoload;
    $client = new \Anthropic\Client(apiKey: $cfg['api_key']);
    try {
        $msg = $client->messages->create(
            model: $cfg['model'] ?: SPX_DEFAULT_MODELS['anthropic'],
            maxTokens: 16000,
            system: $system,
            messages: [['role' => 'user', 'content' => $user]],
        );
    } catch (\Anthropic\Core\Exceptions\AuthenticationException $e) {
        throw new RuntimeException('Claude API key 无效 / invalid API key');
    } catch (\Anthropic\Core\Exceptions\RateLimitException $e) {
        throw new RuntimeException('Claude 速率限制，请稍后重试 / rate limited');
    } catch (\Anthropic\Core\Exceptions\APIStatusException $e) {
        throw new RuntimeException('Claude API error: ' . $e->getMessage());
    } catch (\Anthropic\Core\Exceptions\APIConnectionException $e) {
        throw new RuntimeException('无法连接 Claude API / connection error');
    }
    if (($msg->stopReason ?? null) === 'refusal') throw new RuntimeException('Claude declined this request (refusal).');
    $text = '';
    foreach ($msg->content as $block) if ($block->type === 'text') $text .= $block->text;
    return $text;
}

function spx_ai_openai_like(string $base, array $cfg, string $system, string $user): string {
    $model = $cfg['model'] ?: (SPX_DEFAULT_MODELS[$cfg['provider']] ?? '');
    if ($model === '') throw new RuntimeException('请在设置里填写模型名称 / model name required');
    $headers = !empty($cfg['api_key']) ? ['Authorization' => 'Bearer ' . $cfg['api_key']] : [];
    $out = spx_post_json(rtrim($base, '/') . '/chat/completions', ['model' => $model,
        'messages' => [['role' => 'system', 'content' => $system], ['role' => 'user', 'content' => $user]]], $headers);
    return (string)($out['choices'][0]['message']['content'] ?? '');
}

function spx_ai_gemini(array $cfg, string $system, string $user): string {
    $model = $cfg['model'] ?: SPX_DEFAULT_MODELS['gemini'];
    $out = spx_post_json('https://generativelanguage.googleapis.com/v1beta/models/' . rawurlencode($model) . ':generateContent', [
        'systemInstruction' => ['parts' => [['text' => $system]]],
        'contents' => [['role' => 'user', 'parts' => [['text' => $user]]]],
    ], ['x-goog-api-key' => $cfg['api_key']]);
    $parts = $out['candidates'][0]['content']['parts'] ?? null;
    if ($parts === null) throw new RuntimeException('Gemini returned no candidates');
    return implode('', array_map(fn($p) => $p['text'] ?? '', $parts));
}

function spx_ai_analyze(array $cfg, array $snap, array $events): string {
    $p = $cfg['provider'] ?? '';
    if ($p !== 'compatible' && empty($cfg['api_key'])) throw new RuntimeException('请先在设置中填写 API Key / set an API key in Settings first');
    $system = spx_system_prompt(); $user = spx_user_prompt($snap, $events, $cfg['language'] ?? 'zh');
    switch ($p) {
        case 'anthropic': return spx_ai_anthropic($cfg, $system, $user);
        case 'openai': return spx_ai_openai_like('https://api.openai.com/v1', $cfg, $system, $user);
        case 'gemini': return spx_ai_gemini($cfg, $system, $user);
        case 'compatible':
            if (empty($cfg['base_url'])) throw new RuntimeException('请填写 Base URL，例如 http://localhost:11434/v1 / base URL required');
            return spx_ai_openai_like($cfg['base_url'], $cfg, $system, $user);
    }
    throw new RuntimeException('未选择 AI 提供商 / no provider selected');
}
