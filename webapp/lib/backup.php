<?php
// Build date-scoped downloads. Mirrors webapp/backup.py.
declare(strict_types=1);

const SPX_BACKUP_RAW_FIELDS = ['date', 'series', 'symbol', 'provider', 'open', 'high', 'low', 'close', 'volume'];
const SPX_BACKUP_LEVEL_FIELDS = ['date', 'provenance', 'observed_at', 'provider', 'level', 'action', 'zone', 'r',
    'positive_signals', 'negative_signals'];
const SPX_BACKUP_FORMATS = ['csv' => 'text/csv; charset=utf-8', 'zip' => 'application/zip', 'tar.gz' => 'application/gzip'];

function spx_backup_options(array $params, DateTimeImmutable $today): array {
    $kind = $params['kind'] ?? 'both';
    $format = $params['format'] ?? 'zip';
    if (!in_array($kind, ['raw', 'levels', 'both'], true)) throw new InvalidArgumentException('kind must be raw, levels, or both');
    if (!is_string($format) || !isset(SPX_BACKUP_FORMATS[$format])) {
        throw new InvalidArgumentException('format must be csv, zip, or tar.gz');
    }
    $start = $params['start'] ?? '';
    $end = $params['end'] ?? '';
    $days = $params['days'] ?? '';
    if (!is_string($start) || !is_string($end) || !is_string($days)) {
        throw new InvalidArgumentException('days, start, and end must be single values');
    }
    if ($start !== '' || $end !== '') {
        if ($days !== '' || !preg_match('/^[0-9]{4}-[0-9]{2}-[0-9]{2}$/D', $start)
            || !preg_match('/^[0-9]{4}-[0-9]{2}-[0-9]{2}$/D', $end)) {
            throw new InvalidArgumentException('use days, or both start and end in YYYY-MM-DD format');
        }
        $first = DateTimeImmutable::createFromFormat('!Y-m-d', $start, $today->getTimezone());
        $last = DateTimeImmutable::createFromFormat('!Y-m-d', $end, $today->getTimezone());
        if (!$first || !$last || $first->format('Y-m-d') !== $start || $last->format('Y-m-d') !== $end
            || str_starts_with($start, '0000') || str_starts_with($end, '0000')) {
            throw new InvalidArgumentException('start and end must be valid calendar dates');
        }
        if ($first > $last || $first->diff($last)->days >= 365 || $end > $today->format('Y-m-d')) {
            throw new InvalidArgumentException('date range must be 1–365 days long and end on or before today');
        }
    } else {
        $days = $days === '' ? '30' : $days;
        if (!preg_match('/^[0-9]{1,3}$/D', $days) || (int)$days < 1 || (int)$days > 365) {
            throw new InvalidArgumentException('days must be an integer from 1 to 365');
        }
        $last = $today;
        $first = $today->modify('-' . ((int)$days - 1) . ' days');
    }
    return ['start' => $first->format('Y-m-d'), 'end' => $last->format('Y-m-d'), 'kind' => $kind, 'format' => $format];
}

function spx_backup_in_range($day, array $options): bool {
    return is_string($day) && $day >= $options['start'] && $day <= $options['end'];
}

function spx_backup_number($value): int|float|null {
    return (is_int($value) || is_float($value)) && is_finite($value) ? $value : null;
}

function spx_backup_raw_rows(array $data, array $options, string $provider): array {
    $rows = [];
    foreach ($data as $key => $series) {
        foreach ($series['bars'] ?? [] as $bar) {
            if (!spx_backup_in_range($bar['date'] ?? null, $options)) continue;
            $row = ['date' => $bar['date'], 'series' => $key, 'symbol' => $series['symbol'] ?? null,
                'provider' => ($series['provider'] ?? '') ?: (($series['source'] ?? '') ?: $provider)];
            foreach (['open', 'high', 'close', 'volume'] as $field) $row[$field] = spx_backup_number($bar[$field] ?? null);
            $row['low'] = spx_backup_number(array_key_exists('raw_low', $bar) ? $bar['raw_low'] : ($bar['low'] ?? null));
            $rows[] = $row;
        }
    }
    usort($rows, fn($a, $b) => [$a['date'], $a['series']] <=> [$b['date'], $b['series']]);
    return $rows;
}

function spx_backup_level_row(string $day, array $signal, string $provenance, ?string $provider): array {
    $row = ['date' => $day, 'provenance' => $provenance, 'observed_at' => $signal['at'] ?? null, 'provider' => $provider,
        'level' => $signal['level'] ?? null, 'action' => $signal['action'] ?? null, 'zone' => $signal['zone'] ?? null,
        'r' => spx_backup_number($signal['r'] ?? null)];
    foreach (['positive', 'negative'] as $group) {
        $keys = array_filter(array_column($signal[$group] ?? [], 'key'), 'is_string');
        $row[$group . '_signals'] = implode('|', $keys);
    }
    return $row;
}

function spx_backup_level_rows(array $chart, array $observations, array $options, string $provider): array {
    $rows = [];
    foreach ($chart['sessions'] ?? [] as $session) {
        if (!empty($session['signal']) && spx_backup_in_range($session['date'] ?? null, $options)) {
            $rows[] = spx_backup_level_row($session['date'], $session['signal'], 'replay', $provider);
        }
    }
    foreach ($observations as $observed) {
        if (spx_backup_in_range($observed['date'] ?? null, $options)) {
            $source = ($observed['provider'] ?? '') ?: ($observed['source'] ?? null);
            $rows[] = spx_backup_level_row($observed['date'], $observed, 'recorded', $source);
        }
    }
    usort($rows, fn($a, $b) => [$a['date'], $a['provenance']] <=> [$b['date'], $b['provenance']]);
    return $rows;
}

function spx_backup_plain_cell($value): string {
    // CSV files can be opened directly in spreadsheets. Keep untrusted strings inert.
    if (is_string($value) && preg_match('/^(?:[\t\r\n]|\s*[=+\-@])/', $value)) return "'" . $value;
    if (is_float($value) && is_finite($value)) return json_encode($value, JSON_PRESERVE_ZERO_FRACTION | JSON_THROW_ON_ERROR);
    return is_string($value) || is_int($value) ? (string)$value : '';
}

function spx_backup_csv(array $rows, array $fields): string {
    $stream = fopen('php://temp', 'w+b');
    try {
        fputcsv($stream, $fields, ',', '"', '', "\r\n");
        foreach ($rows as $row) {
            $values = array_map(fn($field) => spx_backup_plain_cell($row[$field] ?? null), $fields);
            fputcsv($stream, $values, ',', '"', '', "\r\n");
        }
        rewind($stream);
        return stream_get_contents($stream);
    } finally {
        fclose($stream);
    }
}

function spx_backup_coverage(array $rows): array {
    return ['rows' => count($rows), 'first' => $rows[0]['date'] ?? null,
        'last' => $rows[array_key_last($rows)]['date'] ?? null];
}

function spx_backup_zip(array $files): string {
    // Store fixed, small CSV files without relying on the optional ZipArchive extension.
    $local = '';
    $central = '';
    $dosDate = 33; // ZIP's first representable date, 1980-01-01.
    foreach ($files as $filename => $content) {
        $length = strlen($content);
        $nameLength = strlen($filename);
        $crc = crc32($content);
        $central .= pack('VvvvvvvVVVvvvvvVV', 0x02014b50, 20, 20, 0, 0, 0, $dosDate,
            $crc, $length, $length, $nameLength, 0, 0, 0, 0, 0, strlen($local)) . $filename;
        $local .= pack('VvvvvvVVVvv', 0x04034b50, 20, 0, 0, 0, $dosDate, $crc, $length, $length, $nameLength, 0)
            . $filename . $content;
    }
    $count = count($files);
    return $local . $central . pack('VvvvvVVv', 0x06054b50, 0, 0, $count, $count, strlen($central), strlen($local), 0);
}

function spx_backup_tar_gz(array $files): string {
    $tar = '';
    foreach ($files as $filename => $content) {
        // Fields follow the POSIX ustar header. Only fixed short ASCII names are used.
        $header = str_pad($filename, 100, "\0") . sprintf("%07o\0%07o\0%07o\0%011o\0%011o\0", 0644, 0, 0, strlen($content), 0)
            . '        ' . '0' . str_repeat("\0", 100) . "ustar\0" . '00' . str_repeat("\0", 247);
        $checksum = array_sum(unpack('C*', $header));
        $tar .= substr_replace($header, sprintf("%06o\0 ", $checksum), 148, 8)
            . $content . str_repeat("\0", (512 - strlen($content) % 512) % 512);
    }
    $compressed = gzencode($tar . str_repeat("\0", 1024));
    if ($compressed === false) throw new RuntimeException('could not compress the backup');
    return $compressed;
}

function spx_build_backup(array $options, array $rawData, array $chart, array $observations, array $errors = []): array {
    $format = $options['format'];
    $kind = $options['kind'];
    $provider = ($chart['source'] ?? '') ?: 'Yahoo Finance';
    $raw = in_array($kind, ['raw', 'both'], true) ? spx_backup_raw_rows($rawData, $options, $provider) : null;
    $levels = in_array($kind, ['levels', 'both'], true) ? spx_backup_level_rows($chart, $observations, $options, $provider) : null;
    $name = "spx-{$kind}-{$options['start']}-to-{$options['end']}.{$format}";
    $mime = SPX_BACKUP_FORMATS[$format];
    if ($format === 'csv') {
        if ($levels === null) return [$name, $mime, spx_backup_csv($raw, SPX_BACKUP_RAW_FIELDS)];
        if ($raw === null) return [$name, $mime, spx_backup_csv($levels, SPX_BACKUP_LEVEL_FIELDS)];
        $fields = array_merge(['record_type'], SPX_BACKUP_RAW_FIELDS, array_diff(SPX_BACKUP_LEVEL_FIELDS, SPX_BACKUP_RAW_FIELDS));
        $rows = array_merge(array_map(fn($row) => ['record_type' => 'raw'] + $row, $raw),
            array_map(fn($row) => ['record_type' => 'level'] + $row, $levels));
        return [$name, $mime, spx_backup_csv($rows, $fields)];
    }

    $manifest = ['schema_version' => 1, 'start' => $options['start'], 'end' => $options['end'],
        'calendar_timezone' => 'America/New_York', 'provider_issue_count' => count($errors), 'coverage' => [],
        'notes' => ['The requested range is inclusive. Only available data is exported.',
            'Recorded levels are saved observations. Replayed levels use current rules and observation zones.']];
    $files = [];
    if ($raw !== null) {
        $files['raw.csv'] = spx_backup_csv($raw, SPX_BACKUP_RAW_FIELDS);
        $manifest['coverage']['raw'] = spx_backup_coverage($raw);
    }
    if ($levels !== null) {
        $files['levels.csv'] = spx_backup_csv($levels, SPX_BACKUP_LEVEL_FIELDS);
        $manifest['coverage']['levels'] = spx_backup_coverage($levels);
    }
    $files['manifest.json'] = json_encode($manifest, JSON_PRETTY_PRINT | JSON_UNESCAPED_SLASHES | JSON_THROW_ON_ERROR) . "\n";
    return [$name, $mime, $format === 'zip' ? spx_backup_zip($files) : spx_backup_tar_gz($files)];
}
