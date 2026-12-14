<?php
// Оцінка й кількість відгуків Dr. Gomon на Barb.ua — для рядка під Google-відгуками
// на головній сторінці (a188dd94…php). Беремо з банера програми «Амбасадор Barb»: це SVG,
// який Barb сам оновлює («Рейтинг 10», «12 відгуків»). Кеш на добу в /tmp.
// Barb недоступний або змінив формат — показуємо останнє збережене значення;
// якщо ще нічого не збережено — null, і рядок виводиться без цифр.
// Сторінок тут немає: файл лише підключається з головної.

const BARB_BANNER_URL = 'https://barb.ua/p/50603-dark-r-bg.svg';

function barb_parse_banner($svg) {
    if (!is_string($svg)
        || !preg_match('/Рейтинг\s+([0-9]+(?:[.,][0-9]+)?)/u', $svg, $r)
        || !preg_match('/([0-9]+)\s+відгук/u', $svg, $c)) {
        return null;
    }
    return ['rating' => str_replace('.', ',', $r[1]), 'count' => (int)$c[1]];
}

// Кеш у спільному /tmp: не довіряємо ні типу файлу, ні вмісту (символьне посилання,
// підкладене кимось іншим, чи вигадані цифри) — лише звичайний файл і лише
// оцінка на кшталт «10» / «9,8» з цілою кількістю відгуків.
function barb_valid($d) {
    return is_array($d) && isset($d['rating'], $d['count'])
        && is_string($d['rating']) && preg_match('/^[0-9]{1,2}(,[0-9]{1,2})?$/', $d['rating'])
        && is_int($d['count']) && $d['count'] >= 0 && $d['count'] < 100000;
}

function barb_save($cache, $data) {
    if (is_link($cache)) {
        return;
    }
    // Тимчасовий файл (tempnam створює його ексклюзивно) і rename: навіть підкладене
    // посилання буде замінено, а не використано для запису в чужий файл
    $tmp = @tempnam(dirname($cache), 'barb');
    if ($tmp === false) {
        return;
    }
    if (@file_put_contents($tmp, json_encode($data)) === false || !@rename($tmp, $cache)) {
        @unlink($tmp);
    }
}

function barb_stats($cache = null, $fetch = null) {
    $cache = $cache ?: sys_get_temp_dir() . '/drgomon_barb_stats.json';
    $saved = null;
    if (is_file($cache) && !is_link($cache)) {
        $saved = json_decode((string)@file_get_contents($cache), true);
        if (!barb_valid($saved) && $saved !== ['rating' => null, 'count' => null]) {
            $saved = null;
        }
    }
    if (is_array($saved) && time() - (int)@filemtime($cache) < 86400) {
        return barb_valid($saved) ? $saved : null;
    }
    if ($fetch === null) {
        $fetch = function () {
            $ctx = stream_context_create(['http' => [
                'timeout' => 3, 'user_agent' => 'Mozilla/5.0 (compatible; drgomon.beauty)']]);
            return @file_get_contents(BARB_BANNER_URL, false, $ctx);
        };
    }
    $fresh = barb_parse_banner($fetch());
    if ($fresh !== null && !barb_valid($fresh)) {
        $fresh = null;
    }
    $data = $fresh ?: (is_array($saved) ? $saved : ['rating' => null, 'count' => null]);
    // Записуємо й при невдачі: наступна спроба — за добу, а не на кожному відкритті сторінки
    barb_save($cache, $data);
    return barb_valid($data) ? $data : null;
}

function barb_reviews_word($n) {
    return ($n % 10 == 1 && $n % 100 != 11) ? 'відгуку' : 'відгуків';
}
