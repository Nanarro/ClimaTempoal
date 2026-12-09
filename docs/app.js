'use strict';

const WEATHER_CACHE_KEY = 'climatempoal-weather-cache-v1';
const THEME_KEY = 'climatempoal-theme';
const CACHE_TTL_MS = 10 * 60 * 1000;
const INTERPRETATION_MAX_AGE_MS = 6 * 60 * 60 * 1000;
const SITE_URL = 'https://nanarro.github.io/ClimaTempoal/';
const FETCH_TIMEOUT_MS = 12000;
const TIME_ZONE = 'America/Mexico_City';

const elements = {
  themeToggle: document.querySelector('#theme-toggle'),
  themeLabel: document.querySelector('#theme-label'),
  statusDot: document.querySelector('#status-dot'),
  statusText: document.querySelector('#status-text'),
  statusTimes: document.querySelector('#status-times'),
  notice: document.querySelector('#weather-notice'),
  currentIcon: document.querySelector('#current-icon'),
  currentTemp: document.querySelector('#current-temp'),
  currentCondition: document.querySelector('#current-condition'),
  currentFeels: document.querySelector('#current-feels'),
  currentSummary: document.querySelector('#current-summary'),
  summarySource: document.querySelector('#summary-source'),
  whatsappCardButton: document.querySelector('#whatsapp-card-button'),
  sunrise: document.querySelector('#sunrise'),
  sunset: document.querySelector('#sunset'),
  uvMax: document.querySelector('#uv-max'),
  uvNote: document.querySelector('#uv-note'),
  humidity: document.querySelector('#metric-humidity'),
  rain: document.querySelector('#metric-rain'),
  rainDetail: document.querySelector('#metric-rain-detail'),
  wind: document.querySelector('#metric-wind'),
  windDetail: document.querySelector('#metric-wind-detail'),
  pressure: document.querySelector('#metric-pressure'),
  pressureDetail: document.querySelector('#metric-pressure-detail'),
  cloud: document.querySelector('#metric-cloud'),
  hourlyChart: document.querySelector('#hourly-chart'),
  hourlySummary: document.querySelector('#hourly-summary'),
  dailyGrid: document.querySelector('#daily-grid'),
  archiveContent: document.querySelector('#archive-content'),
  dialog: document.querySelector('#card-dialog'),
  dialogClose: document.querySelector('#dialog-close'),
  dialogImage: document.querySelector('#dialog-image'),
  dialogCaption: document.querySelector('#dialog-caption'),
  dialogLink: document.querySelector('#dialog-link'),
  shareDialog: document.querySelector('#share-dialog'),
  sharePreview: document.querySelector('#share-preview'),
  shareStatus: document.querySelector('#share-status'),
  shareButton: document.querySelector('#share-button'),
  downloadShareButton: document.querySelector('#download-share-button'),
  closeShareButton: document.querySelector('#close-share-button'),
  closeShareActionButton: document.querySelector('#close-share-action-button'),
  whatsappFallbackLink: document.querySelector('#whatsapp-fallback-link')
};

let weatherCache = readWeatherCache();
let isFetchingWeather = false;
let latestWeatherData = weatherCache?.data || null;
let localSummaryText = 'Estamos consultando la información más reciente disponible.';
let interpretation = null;
let lastInterpretationAttemptAt = 0;
let generatedShareCard = null;

function isFiniteNumber(value) {
  return typeof value === 'number' && Number.isFinite(value);
}

function formatNumber(value, maximumFractionDigits = 0) {
  if (!isFiniteNumber(value)) return '—';
  return new Intl.NumberFormat('es-419', { maximumFractionDigits }).format(value);
}

function formatTemp(value) {
  return isFiniteNumber(value) ? `${formatNumber(Math.round(value))}°` : '—';
}

function timeFromIso(value) {
  if (typeof value !== 'string') return '—';
  const match = value.match(/T(\d{2}:\d{2})/);
  return match ? match[1] : '—';
}

function formatQueryTime(timestamp) {
  if (!isFiniteNumber(timestamp)) return '—';
  return new Intl.DateTimeFormat('es-419', {
    timeZone: TIME_ZONE,
    day: 'numeric',
    month: 'short',
    hour: '2-digit',
    minute: '2-digit',
    hourCycle: 'h23'
  }).format(new Date(timestamp));
}

function formatCardDate(card) {
  const raw = card.sent_at || card.date;
  const date = raw ? new Date(raw) : null;
  if (!date || Number.isNaN(date.getTime())) return 'Fecha no indicada';
  return new Intl.DateTimeFormat('es-419', {
    timeZone: TIME_ZONE,
    weekday: 'long',
    day: 'numeric',
    month: 'long',
    year: 'numeric',
    hour: card.sent_at ? '2-digit' : undefined,
    minute: card.sent_at ? '2-digit' : undefined,
    hourCycle: 'h23'
  }).format(date);
}

function cardinalDirection(degrees) {
  if (!isFiniteNumber(degrees)) return 'dirección no indicada';
  const points = [
    'norte', 'norte-noreste', 'noreste', 'este-noreste',
    'este', 'este-sureste', 'sureste', 'sur-sureste',
    'sur', 'sur-suroeste', 'suroeste', 'oeste-suroeste',
    'oeste', 'oeste-noroeste', 'noroeste', 'norte-noroeste'
  ];
  const normalized = ((degrees % 360) + 360) % 360;
  return points[Math.round(normalized / 22.5) % 16];
}

function conditionForCode(code, isDay = 1) {
  const conditions = {
    0: isDay ? 'Despejado' : 'Despejado de noche',
    1: 'Mayormente despejado',
    2: 'Parcialmente nublado',
    3: 'Nublado',
    45: 'Niebla',
    48: 'Niebla con escarcha',
    51: 'Llovizna ligera',
    53: 'Llovizna',
    55: 'Llovizna intensa',
    56: 'Llovizna helada ligera',
    57: 'Llovizna helada intensa',
    61: 'Lluvia ligera',
    63: 'Lluvia',
    65: 'Lluvia intensa',
    66: 'Lluvia helada ligera',
    67: 'Lluvia helada intensa',
    71: 'Nieve ligera',
    73: 'Nieve',
    75: 'Nieve intensa',
    77: 'Granos de nieve',
    80: 'Chubascos ligeros',
    81: 'Chubascos',
    82: 'Chubascos intensos',
    85: 'Chubascos de nieve ligeros',
    86: 'Chubascos de nieve intensos',
    95: 'Tormenta',
    96: 'Tormenta con granizo ligero',
    99: 'Tormenta con granizo intenso'
  };
  return conditions[code] || 'Condición variable';
}

function iconTypeForCode(code, isDay = 1) {
  if (code === 0 || code === 1) return isDay ? 'sun' : 'moon';
  if (code === 2) return isDay ? 'partly' : 'cloud';
  if (code === 3) return 'cloud';
  if (code === 45 || code === 48) return 'fog';
  if ([51, 53, 55, 56, 57].includes(code)) return 'drizzle';
  if ([61, 63, 65, 66, 67, 80, 81, 82].includes(code)) return 'rain';
  if ([71, 73, 75, 77, 85, 86].includes(code)) return 'snow';
  if ([95, 96, 99].includes(code)) return 'storm';
  return 'cloud';
}

function weatherIconSvg(code, isDay = 1) {
  const type = iconTypeForCode(code, isDay);
  const paths = {
    sun: '<circle cx="12" cy="12" r="4"></circle><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"></path>',
    moon: '<path d="M20.5 15.5A8.5 8.5 0 0 1 8.5 3.5 8.5 8.5 0 1 0 20.5 15.5Z"></path><path d="m18 4 .4 1.2L19.6 5.6l-1.2.4L18 7.2l-.4-1.2-1.2-.4 1.2-.4Z"></path>',
    partly: '<circle cx="8" cy="8" r="3"></circle><path d="M8 2v1.5M2.8 8H4.3M4.3 4.3l1 1M11.7 4.3l-1 1"></path><path d="M9 20h8.5a4 4 0 0 0 .7-7.9A5.5 5.5 0 0 0 7.6 14 3.7 3.7 0 0 0 9 20Z"></path>',
    cloud: '<path d="M7 18a5 5 0 1 1 .9-9.9A6 6 0 0 1 19.5 10 4.5 4.5 0 0 1 18 18H7Z"></path>',
    fog: '<path d="M7 13a5 5 0 1 1 .9-9.9A6 6 0 0 1 19.5 5 4.5 4.5 0 0 1 18 13H7Z"></path><path d="M4 17h16M6 21h12"></path>',
    drizzle: '<path d="M7 14a5 5 0 1 1 .9-9.9A6 6 0 0 1 19.5 6 4.5 4.5 0 0 1 18 14H7Z"></path><path d="M9 18h.01M13 18h.01M17 18h.01M11 21h.01M15 21h.01"></path>',
    rain: '<path d="M7 14a5 5 0 1 1 .9-9.9A6 6 0 0 1 19.5 6 4.5 4.5 0 0 1 18 14H7Z"></path><path d="m9 17-1 3M14 17l-1 3M19 17l-1 3"></path>',
    snow: '<path d="M7 14a5 5 0 1 1 .9-9.9A6 6 0 0 1 19.5 6 4.5 4.5 0 0 1 18 14H7Z"></path><path d="M9 18h.01M13 18h.01M17 18h.01M11 21h.01M15 21h.01"></path>',
    storm: '<path d="M7 14a5 5 0 1 1 .9-9.9A6 6 0 0 1 19.5 6 4.5 4.5 0 0 1 18 14H7Z"></path><path d="m13 14-3 5h4l-2 4 5-6h-4l2-3Z"></path>'
  };
  return `<svg viewBox="0 0 24 24" aria-hidden="true">${paths[type]}</svg>`;
}

function setTheme(theme, save = false) {
  const nextTheme = theme === 'dark' ? 'dark' : 'light';
  document.documentElement.dataset.theme = nextTheme;
  const isDark = nextTheme === 'dark';
  elements.themeToggle.setAttribute('aria-pressed', String(isDark));
  elements.themeToggle.setAttribute('aria-label', isDark ? 'Activar tema claro' : 'Activar tema oscuro');
  elements.themeLabel.textContent = isDark ? 'Claro' : 'Oscuro';
  if (save) {
    try { localStorage.setItem(THEME_KEY, nextTheme); } catch (_) { /* El tema sigue activo en esta visita. */ }
  }
}

function readWeatherCache() {
  try {
    const raw = localStorage.getItem(WEATHER_CACHE_KEY);
    if (!raw) return null;
    const parsed = JSON.parse(raw);
    if (!parsed || !isFiniteNumber(parsed.fetchedAt) || !parsed.data?.current) return null;
    return parsed;
  } catch (_) {
    return null;
  }
}

function saveWeatherCache(cache) {
  weatherCache = cache;
  try {
    localStorage.setItem(WEATHER_CACHE_KEY, JSON.stringify(cache));
  } catch (_) {
    // La página sigue funcionando con el dato en memoria.
  }
}

function setStatus(kind, text, cache = weatherCache) {
  elements.statusDot.className = `status-dot${kind ? ` is-${kind}` : ''}`;
  elements.statusText.textContent = text;
  if (cache?.data?.current?.time) {
    elements.statusTimes.textContent =
      `Dato de las ${timeFromIso(cache.data.current.time)} · Consulta: ${formatQueryTime(cache.fetchedAt)} (hora de Tempoal)`;
  } else {
    elements.statusTimes.textContent = '';
  }
}

function showNotice(message) {
  elements.notice.textContent = message;
  elements.notice.hidden = !message;
}

function uvDescription(uv) {
  if (!isFiniteNumber(uv)) return 'El índice UV ayuda a decidir protección contra el sol.';
  if (uv < 3) return 'Riesgo bajo; aun así, cuida tu piel si estarás mucho tiempo fuera.';
  if (uv < 6) return 'Riesgo moderado; usa sombra, gorra o protector solar.';
  if (uv < 8) return 'Riesgo alto; busca sombra y usa protección solar.';
  if (uv < 11) return 'Riesgo muy alto; evita el sol fuerte y protégete bien.';
  return 'Riesgo extremo; evita exponerte al sol del mediodía.';
}

function currentSummary(current) {
  const rain = isFiniteNumber(current.precipitation) ? current.precipitation : 0;
  const wind = isFiniteNumber(current.wind_speed_10m) ? current.wind_speed_10m : null;
  const parts = [];
  if (rain > 0) {
    parts.push(`Se registra precipitación de ${formatNumber(rain, 1)} mm en este momento.`);
  } else {
    parts.push('No se registra lluvia en este momento.');
  }
  if (wind !== null) {
    parts.push(`El viento sopla a ${formatNumber(Math.round(wind))} km/h desde el ${cardinalDirection(current.wind_direction_10m)}.`);
  }
  return parts.join(' ');
}

function validInterpretation() {
  if (!interpretation?.text || !isFiniteNumber(interpretation.generatedAt)) return null;
  const age = Date.now() - interpretation.generatedAt;
  return age >= -15 * 60 * 1000 && age <= INTERPRETATION_MAX_AGE_MS
    ? interpretation
    : null;
}

function effectiveSummaryText() {
  return validInterpretation()?.text || localSummaryText;
}

function updateSummary() {
  const currentInterpretation = validInterpretation();
  elements.currentSummary.textContent = effectiveSummaryText();
  if (currentInterpretation) {
    const time = new Intl.DateTimeFormat('es-419', {
      timeZone: TIME_ZONE,
      hour: '2-digit',
      minute: '2-digit',
      hourCycle: 'h23'
    }).format(new Date(currentInterpretation.generatedAt));
    const source = currentInterpretation.source || 'Gemini';
    elements.summarySource.textContent = `Interpretación de ${source} · actualizada ${time}`;
  } else {
    elements.summarySource.textContent = 'Resumen automático de la web';
  }
}

async function loadInterpretation() {
  lastInterpretationAttemptAt = Date.now();
  try {
    const data = await fetchJsonWithTimeout('data/interpretacion.json', {
      cache: 'no-cache',
      headers: { Accept: 'application/json' }
    });
    const text = typeof data?.text === 'string' ? data.text.trim() : '';
    const generatedAt = Date.parse(data?.generated_at || '');
    interpretation = text && Number.isFinite(generatedAt)
      ? {
          text,
          generatedAt,
          weatherTime: typeof data.weather_time === 'string' ? data.weather_time : '',
          source: typeof data.source === 'string' && data.source.trim()
            ? data.source.trim()
            : 'Gemini'
        }
      : null;
  } catch (_) {
    interpretation = null;
  }
  updateSummary();
}

function renderCurrent(data) {
  latestWeatherData = data;
  const current = data.current || {};
  const today = data.daily || {};
  elements.whatsappCardButton.disabled = !data.current;
  elements.currentIcon.innerHTML = weatherIconSvg(current.weather_code, current.is_day);
  elements.currentTemp.textContent = isFiniteNumber(current.temperature_2m)
    ? formatNumber(Math.round(current.temperature_2m))
    : '—';
  elements.currentCondition.textContent = conditionForCode(current.weather_code, current.is_day);
  elements.currentFeels.textContent = isFiniteNumber(current.apparent_temperature)
    ? `Sensación térmica: ${formatTemp(current.apparent_temperature)}`
    : 'Sensación térmica: —';
  localSummaryText = currentSummary(current);
  updateSummary();

  elements.sunrise.textContent = timeFromIso(today.sunrise?.[0]);
  elements.sunset.textContent = timeFromIso(today.sunset?.[0]);
  const uv = today.uv_index_max?.[0];
  elements.uvMax.textContent = isFiniteNumber(uv) ? formatNumber(uv, 1) : '—';
  elements.uvNote.textContent = uvDescription(uv);

  elements.humidity.textContent = isFiniteNumber(current.relative_humidity_2m)
    ? `${formatNumber(Math.round(current.relative_humidity_2m))}%`
    : '—';

  elements.rain.textContent = isFiniteNumber(current.precipitation)
    ? `${formatNumber(current.precipitation, 1)} mm`
    : '—';
  const rainParts = [];
  if (isFiniteNumber(current.rain)) rainParts.push(`lluvia ${formatNumber(current.rain, 1)} mm`);
  if (isFiniteNumber(current.showers)) rainParts.push(`chubascos ${formatNumber(current.showers, 1)} mm`);
  elements.rainDetail.textContent = rainParts.length
    ? rainParts.join(' · ')
    : 'Precipitación registrada';

  elements.wind.textContent = isFiniteNumber(current.wind_speed_10m)
    ? `${formatNumber(Math.round(current.wind_speed_10m))} km/h`
    : '—';
  const gustText = isFiniteNumber(current.wind_gusts_10m)
    ? `ráfagas de ${formatNumber(Math.round(current.wind_gusts_10m))} km/h`
    : 'sin dato de ráfagas';
  elements.windDetail.textContent =
    `Desde el ${cardinalDirection(current.wind_direction_10m)} · ${gustText}`;

  elements.pressure.textContent = isFiniteNumber(current.pressure_msl)
    ? `${formatNumber(Math.round(current.pressure_msl))} hPa`
    : '—';
  elements.pressureDetail.textContent = isFiniteNumber(current.surface_pressure)
    ? `En superficie: ${formatNumber(Math.round(current.surface_pressure))} hPa`
    : 'Presión al nivel del mar';

  elements.cloud.textContent = isFiniteNumber(current.cloud_cover)
    ? `${formatNumber(Math.round(current.cloud_cover))}%`
    : '—';
}

function next24Hours(data) {
  const hourly = data.hourly || {};
  const times = hourly.time || [];
  if (!times.length) return [];
  const currentTime = data.current?.time || '';
  const currentHour = typeof currentTime === 'string' ? `${currentTime.slice(0, 13)}:00` : '';
  let start = times.indexOf(currentHour);
  if (start < 0) start = times.findIndex((time) => time > currentTime);
  if (start < 0) start = Math.max(0, times.length - 24);

  return times.slice(start, start + 24).map((time, offset) => {
    const index = start + offset;
    return {
      time,
      temperature: hourly.temperature_2m?.[index],
      apparent: hourly.apparent_temperature?.[index],
      rainProbability: hourly.precipitation_probability?.[index],
      precipitation: hourly.precipitation?.[index],
      weatherCode: hourly.weather_code?.[index],
      wind: hourly.wind_speed_10m?.[index],
      gusts: hourly.wind_gusts_10m?.[index]
    };
  });
}

function renderHourly(data) {
  const hours = next24Hours(data);
  elements.hourlySummary.replaceChildren();

  if (!hours.length) {
    elements.hourlyChart.innerHTML = '<p class="empty-state">No hay datos por hora disponibles.</p>';
    elements.hourlyChart.setAttribute('aria-label', 'Gráfica no disponible porque faltan datos por hora.');
    return;
  }

  const temps = hours.map((hour) => hour.temperature).filter(isFiniteNumber);
  const rainValues = hours.map((hour) => hour.rainProbability).filter(isFiniteNumber);
  const minTemp = temps.length ? Math.floor(Math.min(...temps) - 1) : 0;
  const maxTemp = temps.length ? Math.ceil(Math.max(...temps) + 1) : 1;
  const tempRange = Math.max(1, maxTemp - minTemp);
  const width = 760;
  const height = 280;
  const padding = { top: 28, right: 24, bottom: 42, left: 48 };
  const plotWidth = width - padding.left - padding.right;
  const plotHeight = height - padding.top - padding.bottom;
  const xFor = (index) => padding.left + (hours.length === 1 ? plotWidth / 2 : (index / (hours.length - 1)) * plotWidth);
  const yFor = (temp) => padding.top + ((maxTemp - temp) / tempRange) * plotHeight;
  const baseline = padding.top + plotHeight;

  const gridLines = [0, 0.5, 1].map((fraction) => {
    const y = padding.top + fraction * plotHeight;
    const value = maxTemp - fraction * tempRange;
    return `<line class="grid-line" x1="${padding.left}" y1="${y}" x2="${width - padding.right}" y2="${y}"></line>` +
      `<text x="${padding.left - 8}" y="${y + 4}" text-anchor="end">${formatNumber(Math.round(value))}°</text>`;
  }).join('');

  const barWidth = Math.max(8, (plotWidth / hours.length) * 0.58);
  const bars = hours.map((hour, index) => {
    const probability = isFiniteNumber(hour.rainProbability) ? Math.min(100, Math.max(0, hour.rainProbability)) : 0;
    const barHeight = (probability / 100) * plotHeight;
    return `<rect class="rain-bar" x="${xFor(index) - barWidth / 2}" y="${baseline - barHeight}" width="${barWidth}" height="${barHeight}" rx="4"><title>${timeFromIso(hour.time)}: ${formatNumber(probability)}% de probabilidad de lluvia</title></rect>`;
  }).join('');

  const points = hours
    .map((hour, index) => isFiniteNumber(hour.temperature) ? [xFor(index), yFor(hour.temperature), hour] : null)
    .filter(Boolean);
  const linePath = points.map(([x, y], index) => `${index === 0 ? 'M' : 'L'}${x.toFixed(1)},${y.toFixed(1)}`).join(' ');
  const areaPath = points.length
    ? `${linePath} L${points[points.length - 1][0].toFixed(1)},${baseline} L${points[0][0].toFixed(1)},${baseline} Z`
    : '';
  const circles = points.map(([x, y, hour]) =>
    `<circle class="temp-point" cx="${x}" cy="${y}" r="4"><title>${timeFromIso(hour.time)}: ${formatTemp(hour.temperature)}</title></circle>`
  ).join('');
  const labels = hours.map((hour, index) => {
    if (index % 3 !== 0 && index !== hours.length - 1) return '';
    return `<text x="${xFor(index)}" y="${height - 14}" text-anchor="middle">${timeFromIso(hour.time)}</text>`;
  }).join('');

  elements.hourlyChart.innerHTML =
    `<svg class="hourly-chart" viewBox="0 0 ${width} ${height}" aria-hidden="true" focusable="false">` +
    `${gridLines}${bars}${areaPath ? `<path class="temp-area" d="${areaPath}"></path>` : ''}` +
    `${linePath ? `<path class="temp-line" d="${linePath}"></path>` : ''}${circles}${labels}</svg>`;

  const maxRain = rainValues.length ? Math.max(...rainValues) : null;
  const tempSummary = temps.length
    ? `Temperatura entre ${formatTemp(Math.min(...temps))} y ${formatTemp(Math.max(...temps))}.`
    : 'Sin datos de temperatura.';
  elements.hourlyChart.setAttribute(
    'aria-label',
    `Gráfica de las próximas 24 horas. ${tempSummary} ` +
    (maxRain === null ? 'Sin dato de probabilidad de lluvia.' : `Probabilidad máxima de lluvia: ${formatNumber(Math.round(maxRain))}%.`)
  );

  hours.filter((_, index) => index % 3 === 0).slice(0, 8).forEach((hour) => {
    const chip = document.createElement('div');
    chip.className = 'hour-chip';
    const time = document.createElement('time');
    time.dateTime = hour.time;
    time.textContent = timeFromIso(hour.time);
    const temp = document.createElement('strong');
    temp.textContent = formatTemp(hour.temperature);
    const rain = document.createElement('span');
    rain.textContent = isFiniteNumber(hour.rainProbability)
      ? `Lluvia ${formatNumber(Math.round(hour.rainProbability))}%`
      : 'Lluvia —';
    chip.append(time, temp, rain);
    elements.hourlySummary.append(chip);
  });
}

function dayLabel(dateString, index) {
  if (index === 0) return 'Hoy';
  const date = new Date(`${dateString}T12:00:00Z`);
  if (Number.isNaN(date.getTime())) return 'Día';
  return new Intl.DateTimeFormat('es-419', {
    timeZone: 'UTC',
    weekday: 'long'
  }).format(date);
}

function shortDateLabel(dateString) {
  const date = new Date(`${dateString}T12:00:00Z`);
  if (Number.isNaN(date.getTime())) return dateString || '—';
  return new Intl.DateTimeFormat('es-419', {
    timeZone: 'UTC',
    day: 'numeric',
    month: 'short'
  }).format(date);
}

function addDetail(list, label, value) {
  const row = document.createElement('div');
  const term = document.createElement('dt');
  const description = document.createElement('dd');
  term.textContent = label;
  description.textContent = value;
  row.append(term, description);
  list.append(row);
}

function renderDaily(data) {
  const daily = data.daily || {};
  const dates = daily.time || [];
  elements.dailyGrid.replaceChildren();

  if (!dates.length) {
    const empty = document.createElement('p');
    empty.className = 'empty-state card';
    empty.textContent = 'No hay pronóstico diario disponible.';
    elements.dailyGrid.append(empty);
    return;
  }

  dates.slice(0, 7).forEach((date, index) => {
    const card = document.createElement('article');
    card.className = 'card day-card';

    const header = document.createElement('header');
    const titleWrap = document.createElement('div');
    const name = document.createElement('span');
    name.className = 'day-name';
    name.textContent = dayLabel(date, index);
    const dateLabel = document.createElement('span');
    dateLabel.className = 'day-date';
    dateLabel.textContent = shortDateLabel(date);
    titleWrap.append(name, dateLabel);
    const icon = document.createElement('div');
    icon.className = 'day-icon';
    icon.innerHTML = weatherIconSvg(daily.weather_code?.[index], 1);
    header.append(titleWrap, icon);

    const condition = document.createElement('p');
    condition.className = 'day-condition';
    condition.textContent = conditionForCode(daily.weather_code?.[index], 1);

    const temps = document.createElement('p');
    temps.className = 'day-temps';
    const max = document.createElement('strong');
    max.textContent = formatTemp(daily.temperature_2m_max?.[index]);
    const min = document.createElement('span');
    min.textContent = `/ ${formatTemp(daily.temperature_2m_min?.[index])}`;
    temps.append(max, min);

    const details = document.createElement('dl');
    details.className = 'day-details';
    const rainProbability = daily.precipitation_probability_max?.[index];
    const rainSum = daily.precipitation_sum?.[index];
    addDetail(details, 'Lluvia', isFiniteNumber(rainProbability)
      ? `${formatNumber(Math.round(rainProbability))}%`
      : '—');
    addDetail(details, 'Acumulado', isFiniteNumber(rainSum)
      ? `${formatNumber(rainSum, 1)} mm`
      : '—');
    const windMax = daily.wind_speed_10m_max?.[index];
    const gustMax = daily.wind_gusts_10m_max?.[index];
    addDetail(details, 'Viento', isFiniteNumber(windMax)
      ? `${formatNumber(Math.round(windMax))} km/h`
      : '—');
    addDetail(details, 'Ráfagas', isFiniteNumber(gustMax)
      ? `${formatNumber(Math.round(gustMax))} km/h`
      : '—');
    addDetail(details, 'Dirección', cardinalDirection(daily.wind_direction_10m_dominant?.[index]));
    const uv = daily.uv_index_max?.[index];
    addDetail(details, 'UV máx.', isFiniteNumber(uv) ? formatNumber(uv, 1) : '—');

    card.append(header, condition, temps, details);
    elements.dailyGrid.append(card);
  });
}

function renderWeather(data) {
  renderCurrent(data);
  renderHourly(data);
  renderDaily(data);
}

function weatherApiUrl() {
  const params = new URLSearchParams({
    latitude: '21.5189',
    longitude: '-98.3867',
    timezone: TIME_ZONE,
    forecast_days: '7',
    current: [
      'temperature_2m', 'apparent_temperature', 'relative_humidity_2m',
      'is_day', 'precipitation', 'rain', 'showers', 'weather_code',
      'cloud_cover', 'pressure_msl', 'surface_pressure',
      'wind_speed_10m', 'wind_direction_10m', 'wind_gusts_10m'
    ].join(','),
    hourly: [
      'temperature_2m', 'apparent_temperature',
      'precipitation_probability', 'precipitation', 'weather_code',
      'wind_speed_10m', 'wind_gusts_10m'
    ].join(','),
    daily: [
      'weather_code', 'temperature_2m_max', 'temperature_2m_min',
      'sunrise', 'sunset', 'precipitation_sum',
      'precipitation_probability_max', 'wind_speed_10m_max',
      'wind_gusts_10m_max', 'wind_direction_10m_dominant', 'uv_index_max'
    ].join(',')
  });
  return `https://api.open-meteo.com/v1/forecast?${params.toString()}`;
}

async function fetchJsonWithTimeout(url, options = {}) {
  const controller = new AbortController();
  const timeout = window.setTimeout(() => controller.abort(), FETCH_TIMEOUT_MS);
  try {
    const response = await fetch(url, { ...options, signal: controller.signal });
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    return await response.json();
  } finally {
    window.clearTimeout(timeout);
  }
}

async function refreshWeather() {
  if (isFetchingWeather) return;

  const cacheAge = weatherCache ? Date.now() - weatherCache.fetchedAt : Infinity;
  if (weatherCache && cacheAge < CACHE_TTL_MS) {
    renderWeather(weatherCache.data);
    setStatus('ok', 'Datos recientes · actualización automática cada 10 minutos.', weatherCache);
    showNotice('');
    return;
  }

  isFetchingWeather = true;
  setStatus('', weatherCache
    ? 'Actualizando datos automáticamente…'
    : 'Cargando datos del clima · actualización automática cada 10 minutos', weatherCache);

  try {
    const data = await fetchJsonWithTimeout(weatherApiUrl(), {
      headers: { Accept: 'application/json' }
    });
    if (!data?.current || !data?.hourly || !data?.daily) {
      throw new Error('Respuesta incompleta de Open-Meteo');
    }
    const cache = { fetchedAt: Date.now(), data };
    saveWeatherCache(cache);
    renderWeather(data);
    setStatus('ok', 'Datos actualizados automáticamente · próxima revisión en 10 minutos.', cache);
    showNotice('');
  } catch (error) {
    if (weatherCache?.data) {
      renderWeather(weatherCache.data);
      setStatus('error', 'No se pudo actualizar automáticamente en este momento.', weatherCache);
      showNotice(
        `No pudimos consultar Open-Meteo ahora. Se muestra el último dato guardado, consultado el ${formatQueryTime(weatherCache.fetchedAt)}. La web volverá a intentarlo automáticamente.`
      );
    } else {
      latestWeatherData = null;
      elements.whatsappCardButton.disabled = true;
      setStatus('error', 'No se pudieron cargar los datos del clima · reintento automático en unos minutos.', null);
      showNotice('No pudimos consultar Open-Meteo y todavía no hay datos guardados en este navegador. La web volverá a intentarlo automáticamente.');
      elements.currentCondition.textContent = 'Datos no disponibles';
      localSummaryText = 'La página seguirá disponible y volverá a consultar el clima automáticamente.';
      updateSummary();
      elements.hourlyChart.innerHTML = '<p class="empty-state">No se pudo cargar la gráfica por hora.</p>';
      elements.dailyGrid.innerHTML = '<p class="empty-state card">No se pudo cargar el pronóstico de la semana.</p>';
    }
  } finally {
    isFetchingWeather = false;
  }
}

function loadImage(src) {
  return new Promise((resolve) => {
    const image = new Image();
    image.onload = () => resolve(image);
    image.onerror = () => resolve(null);
    image.src = src;
  });
}

function roundedRect(ctx, x, y, width, height, radius) {
  const r = Math.min(radius, width / 2, height / 2);
  ctx.beginPath();
  ctx.moveTo(x + r, y);
  ctx.lineTo(x + width - r, y);
  ctx.quadraticCurveTo(x + width, y, x + width, y + r);
  ctx.lineTo(x + width, y + height - r);
  ctx.quadraticCurveTo(x + width, y + height, x + width - r, y + height);
  ctx.lineTo(x + r, y + height);
  ctx.quadraticCurveTo(x, y + height, x, y + height - r);
  ctx.lineTo(x, y + r);
  ctx.quadraticCurveTo(x, y, x + r, y);
  ctx.closePath();
}

function drawImageContain(ctx, image, x, y, width, height) {
  if (!image) return;
  const scale = Math.min(width / image.naturalWidth, height / image.naturalHeight);
  const drawWidth = image.naturalWidth * scale;
  const drawHeight = image.naturalHeight * scale;
  ctx.drawImage(
    image,
    x + (width - drawWidth) / 2,
    y + (height - drawHeight) / 2,
    drawWidth,
    drawHeight
  );
}

function truncateText(text, maxLength) {
  const clean = String(text || '').replace(/\s+/g, ' ').trim();
  if (clean.length <= maxLength) return clean;
  const cut = clean.slice(0, maxLength - 1);
  const lastSpace = cut.lastIndexOf(' ');
  return `${(lastSpace > maxLength * 0.65 ? cut.slice(0, lastSpace) : cut).trim()}…`;
}

function wrapCanvasText(ctx, text, maxWidth, maxLines) {
  const words = String(text || '').replace(/\s+/g, ' ').trim().split(' ').filter(Boolean);
  const lines = [];
  let line = '';

  for (const word of words) {
    const candidate = line ? `${line} ${word}` : word;
    if (ctx.measureText(candidate).width <= maxWidth || !line) {
      line = candidate;
    } else {
      lines.push(line);
      line = word;
      if (lines.length === maxLines) break;
    }
  }
  if (lines.length < maxLines && line) lines.push(line);

  const usedWords = lines.join(' ').split(' ').filter(Boolean).length;
  if (usedWords < words.length && lines.length) {
    let last = lines[lines.length - 1];
    while (last && ctx.measureText(`${last}…`).width > maxWidth) {
      last = last.slice(0, -1).trim();
    }
    lines[lines.length - 1] = `${last}…`;
  }
  return lines;
}

function weatherDateTimeLabel(value) {
  const match = typeof value === 'string'
    ? value.match(/^(\d{4})-(\d{2})-(\d{2})T(\d{2}:\d{2})/)
    : null;
  if (!match) return 'Hora del dato no indicada';
  const [, year, month, day, time] = match;
  const date = new Date(Date.UTC(Number(year), Number(month) - 1, Number(day)));
  const weekday = new Intl.DateTimeFormat('es-419', {
    timeZone: 'UTC',
    weekday: 'long'
  }).format(date);
  const monthName = new Intl.DateTimeFormat('es-419', {
    timeZone: 'UTC',
    month: 'long'
  }).format(date);
  return `${weekday} ${Number(day)} de ${monthName} · ${time} h`;
}

function drawShareMetric(ctx, x, y, width, height, label, value, detail) {
  ctx.save();
  roundedRect(ctx, x, y, width, height, 28);
  ctx.fillStyle = 'rgba(255, 255, 255, 0.13)';
  ctx.fill();
  ctx.strokeStyle = 'rgba(255, 255, 255, 0.28)';
  ctx.lineWidth = 2;
  ctx.stroke();
  ctx.fillStyle = '#bfe3ff';
  ctx.font = '700 27px system-ui, -apple-system, "Segoe UI", sans-serif';
  ctx.fillText(label.toUpperCase(), x + 30, y + 43);
  ctx.fillStyle = '#ffffff';
  ctx.font = '850 52px system-ui, -apple-system, "Segoe UI", sans-serif';
  ctx.fillText(value, x + 30, y + 102);
  ctx.fillStyle = '#d7e9f7';
  ctx.font = '500 27px system-ui, -apple-system, "Segoe UI", sans-serif';
  ctx.fillText(truncateText(detail, 34), x + 30, y + 136);
  ctx.restore();
}

async function generateWhatsAppCard() {
  if (!latestWeatherData?.current) {
    showNotice('Todavía no hay datos del clima para generar la tarjeta. La web los consultará automáticamente.');
    return;
  }

  const originalButtonContent = elements.whatsappCardButton.innerHTML;
  elements.whatsappCardButton.disabled = true;
  elements.whatsappCardButton.setAttribute('aria-busy', 'true');
  elements.whatsappCardButton.textContent = 'Generando tarjeta…';

  try {
    const data = latestWeatherData;
    const current = data.current || {};
    const daily = data.daily || {};
    const [brandLogo, civilLogo, governmentLogo] = await Promise.all([
      loadImage('assets/climatempoal.jpg'),
      loadImage('assets/proteccion-civil.png'),
      loadImage('assets/gobierno-municipal.png')
    ]);

    const canvas = document.createElement('canvas');
    canvas.width = 1080;
    canvas.height = 1350;
    const ctx = canvas.getContext('2d');
    if (!ctx) throw new Error('Canvas no disponible');

    const gradient = ctx.createLinearGradient(0, 0, 1080, 1350);
    gradient.addColorStop(0, '#082f57');
    gradient.addColorStop(0.58, '#0b5cad');
    gradient.addColorStop(1, '#087f78');
    ctx.fillStyle = gradient;
    ctx.fillRect(0, 0, canvas.width, canvas.height);

    ctx.save();
    roundedRect(ctx, 56, 48, 968, 158, 34);
    ctx.fillStyle = '#ffffff';
    ctx.fill();
    ctx.restore();
    drawImageContain(ctx, brandLogo, 76, 68, 118, 118);
    ctx.fillStyle = '#102033';
    ctx.font = '850 54px system-ui, -apple-system, "Segoe UI", sans-serif';
    ctx.fillText('ClimaTempoal', 214, 116);
    ctx.fillStyle = '#52657a';
    ctx.font = '600 30px system-ui, -apple-system, "Segoe UI", sans-serif';
    ctx.fillText('Tempoal, Veracruz', 216, 160);
    drawImageContain(ctx, civilLogo, 676, 66, 142, 122);
    drawImageContain(ctx, governmentLogo, 842, 66, 142, 122);

    ctx.fillStyle = '#ff6b5e';
    ctx.beginPath();
    ctx.arc(72, 258, 11, 0, Math.PI * 2);
    ctx.fill();
    ctx.fillStyle = '#ffffff';
    ctx.font = '900 31px system-ui, -apple-system, "Segoe UI", sans-serif';
    ctx.fillText('TIEMPO ACTUAL · EN VIVO', 98, 269);
    ctx.fillStyle = '#d7e9f7';
    ctx.font = '600 31px system-ui, -apple-system, "Segoe UI", sans-serif';
    ctx.fillText(weatherDateTimeLabel(current.time), 64, 316);

    const temperature = isFiniteNumber(current.temperature_2m)
      ? `${formatNumber(Math.round(current.temperature_2m))}°C`
      : '—°C';
    ctx.fillStyle = '#ffffff';
    ctx.font = '900 205px system-ui, -apple-system, "Segoe UI", sans-serif';
    ctx.fillText(temperature, 56, 515);

    ctx.font = '850 58px system-ui, -apple-system, "Segoe UI", sans-serif';
    ctx.fillText(conditionForCode(current.weather_code, current.is_day), 64, 592);
    ctx.fillStyle = '#d7e9f7';
    ctx.font = '600 36px system-ui, -apple-system, "Segoe UI", sans-serif';
    const feels = isFiniteNumber(current.apparent_temperature)
      ? `Sensación térmica: ${formatTemp(current.apparent_temperature)}`
      : 'Sensación térmica: —';
    const maxMin = `Máxima ${formatTemp(daily.temperature_2m_max?.[0])} · Mínima ${formatTemp(daily.temperature_2m_min?.[0])}`;
    ctx.fillText(`${feels}  |  ${maxMin}`, 64, 648);

    const metricY = 696;
    const metricWidth = 464;
    const metricHeight = 154;
    const metricGap = 40;
    drawShareMetric(
      ctx, 56, metricY, metricWidth, metricHeight,
      'Humedad',
      isFiniteNumber(current.relative_humidity_2m)
        ? `${formatNumber(Math.round(current.relative_humidity_2m))}%`
        : '—',
      'Humedad relativa del aire'
    );
    drawShareMetric(
      ctx, 56 + metricWidth + metricGap, metricY, metricWidth, metricHeight,
      'Viento',
      isFiniteNumber(current.wind_speed_10m)
        ? `${formatNumber(Math.round(current.wind_speed_10m))} km/h`
        : '—',
      isFiniteNumber(current.wind_gusts_10m)
        ? `Ráfagas de ${formatNumber(Math.round(current.wind_gusts_10m))} km/h`
        : `Desde el ${cardinalDirection(current.wind_direction_10m)}`
    );
    drawShareMetric(
      ctx, 56, metricY + metricHeight + 28, metricWidth, metricHeight,
      'Lluvia actual',
      isFiniteNumber(current.precipitation)
        ? `${formatNumber(current.precipitation, 1)} mm`
        : '—',
      'Precipitación registrada'
    );
    drawShareMetric(
      ctx, 56 + metricWidth + metricGap, metricY + metricHeight + 28,
      metricWidth, metricHeight,
      'Prob. de lluvia hoy',
      isFiniteNumber(daily.precipitation_probability_max?.[0])
        ? `${formatNumber(Math.round(daily.precipitation_probability_max[0]))}%`
        : '—',
      'Probabilidad máxima del día'
    );

    const interpretationText = truncateText(effectiveSummaryText(), 330);
    ctx.save();
    roundedRect(ctx, 56, 1080, 968, 154, 28);
    ctx.fillStyle = 'rgba(255, 255, 255, 0.94)';
    ctx.fill();
    ctx.restore();
    ctx.fillStyle = '#0b5cad';
    ctx.font = '850 25px system-ui, -apple-system, "Segoe UI", sans-serif';
    ctx.fillText(validInterpretation() ? 'INTERPRETACIÓN DE GEMINI' : 'RESUMEN DEL CLIMA', 88, 1122);
    ctx.fillStyle = '#102033';
    ctx.font = '550 32px system-ui, -apple-system, "Segoe UI", sans-serif';
    wrapCanvasText(ctx, interpretationText, 904, 3).forEach((line, index) => {
      ctx.fillText(line, 88, 1164 + index * 39);
    });

    ctx.fillStyle = '#ffffff';
    ctx.font = '850 34px system-ui, -apple-system, "Segoe UI", sans-serif';
    ctx.fillText('nanarro.github.io/ClimaTempoal', 64, 1292);
    ctx.fillStyle = '#d7e9f7';
    ctx.font = '600 25px system-ui, -apple-system, "Segoe UI", sans-serif';
    ctx.textAlign = 'right';
    ctx.fillText('Datos de Open-Meteo', 1016, 1292);
    ctx.textAlign = 'left';

    const blob = await new Promise((resolve) => canvas.toBlob(resolve, 'image/png'));
    if (!blob) throw new Error('No se pudo crear la imagen PNG');

    if (generatedShareCard?.url) URL.revokeObjectURL(generatedShareCard.url);
    const stamp = String(current.time || '').replace(/[^0-9]/g, '').slice(0, 12) || 'actual';
    const filename = `climatempoal-${stamp}.png`;
    const shareText =
      `Clima actual en Tempoal: ${temperature}, ${conditionForCode(current.weather_code, current.is_day).toLowerCase()}. ` +
      `Consulta el monitor en ${SITE_URL}`;
    generatedShareCard = {
      blob,
      url: URL.createObjectURL(blob),
      filename,
      text: shareText
    };

    elements.sharePreview.src = generatedShareCard.url;
    elements.shareStatus.textContent = 'Vista previa lista. Pulsa Compartir para elegir WhatsApp u otra aplicación.';
    elements.whatsappFallbackLink.href =
      `https://wa.me/?text=${encodeURIComponent(shareText)}`;
    elements.whatsappFallbackLink.hidden = true;

    if (typeof elements.shareDialog.showModal === 'function') {
      elements.shareDialog.showModal();
    } else {
      downloadGeneratedCard();
      showNotice('Tu navegador no admite la vista previa; la tarjeta PNG se descargó.');
    }
  } catch (_) {
    showNotice('No se pudo generar la tarjeta para WhatsApp en este navegador. Inténtalo de nuevo en unos segundos.');
  } finally {
    elements.whatsappCardButton.innerHTML = originalButtonContent;
    elements.whatsappCardButton.disabled = !latestWeatherData?.current;
    elements.whatsappCardButton.removeAttribute('aria-busy');
  }
}

function downloadGeneratedCard() {
  if (!generatedShareCard) return;
  const link = document.createElement('a');
  link.href = generatedShareCard.url;
  link.download = generatedShareCard.filename;
  document.body.append(link);
  link.click();
  link.remove();
}

function fallbackWhatsAppShare() {
  if (!generatedShareCard) return;
  downloadGeneratedCard();
  elements.whatsappFallbackLink.hidden = false;
  elements.shareStatus.textContent =
    'Este navegador no puede compartir la imagen directamente. Ya se descargó el PNG: abre WhatsApp con el enlace y adjunta manualmente la imagen descargada.';
}

async function shareGeneratedCard() {
  if (!generatedShareCard) return;
  const file = new File(
    [generatedShareCard.blob],
    generatedShareCard.filename,
    { type: 'image/png' }
  );
  let canShareFile = false;
  try {
    canShareFile = Boolean(
      navigator.share &&
      (!navigator.canShare || navigator.canShare({ files: [file] }))
    );
  } catch (_) {
    canShareFile = false;
  }

  if (!canShareFile) {
    fallbackWhatsAppShare();
    return;
  }

  try {
    await navigator.share({
      title: 'Clima actual en Tempoal',
      text: generatedShareCard.text,
      files: [file]
    });
    elements.shareStatus.textContent = 'Tarjeta compartida.';
  } catch (error) {
    if (error?.name === 'AbortError') {
      elements.shareStatus.textContent = 'Compartir cancelado. La tarjeta sigue lista en la vista previa.';
    } else {
      fallbackWhatsAppShare();
    }
  }
}

function cardImageUrl(card) {
  const file = typeof card.file === 'string' ? card.file.trim() : '';
  if (!file) return '';
  try {
    return new URL(file, window.location.href).href;
  } catch (_) {
    return file;
  }
}

function openCardDialog(card) {
  const imageUrl = cardImageUrl(card);
  if (!imageUrl) return;
  const dateText = formatCardDate(card);
  elements.dialogImage.src = imageUrl;
  elements.dialogImage.alt = `Tarjeta ClimaTempoal del ${dateText}`;
  elements.dialogCaption.textContent = card.run_number
    ? `Enviada el ${dateText}. Corrida ${card.run_number}.`
    : `Enviada el ${dateText}.`;
  elements.dialogLink.href = imageUrl;
  if (typeof elements.dialog.showModal === 'function') {
    elements.dialog.showModal();
  } else {
    window.open(imageUrl, '_blank', 'noopener,noreferrer');
  }
}

function createCardButton(card, latest = false) {
  const button = document.createElement('button');
  button.className = 'card-image-button';
  button.type = 'button';
  const dateText = formatCardDate(card);
  button.setAttribute('aria-label', `Abrir tarjeta ClimaTempoal del ${dateText}`);
  const image = document.createElement('img');
  image.src = cardImageUrl(card);
  image.alt = `Tarjeta ClimaTempoal del ${dateText}`;
  image.loading = latest ? 'eager' : 'lazy';
  image.decoding = 'async';
  button.append(image);
  button.addEventListener('click', () => openCardDialog(card));
  return button;
}

function renderArchive(cards) {
  elements.archiveContent.replaceChildren();
  const validCards = cards
    .filter((card) => card && typeof card.file === 'string' && card.file.trim())
    .sort((a, b) => {
      const aTime = Date.parse(a.sent_at || a.date || '');
      const bTime = Date.parse(b.sent_at || b.date || '');
      return (Number.isNaN(bTime) ? 0 : bTime) - (Number.isNaN(aTime) ? 0 : aTime);
    });

  if (!validCards.length) {
    const empty = document.createElement('div');
    empty.className = 'card archive-empty';
    empty.innerHTML =
      '<svg viewBox="0 0 24 24" aria-hidden="true"><rect x="3" y="5" width="18" height="14" rx="2"></rect><circle cx="9" cy="10" r="2"></circle><path d="m5 19 5-5 3 3 3-3 3 3"></path></svg>' +
      '<h3>Todavía no hay tarjetas archivadas</h3>' +
      '<p>La primera tarjeta se guardará aquí en el próximo envío a Telegram.</p>';
    elements.archiveContent.append(empty);
    return;
  }

  const [latest, ...history] = validCards;
  const latestCard = document.createElement('article');
  latestCard.className = 'card archive-latest';
  const figure = document.createElement('figure');
  figure.append(createCardButton(latest, true));
  const meta = document.createElement('div');
  meta.className = 'archive-meta';
  const eyebrow = document.createElement('p');
  eyebrow.className = 'eyebrow';
  eyebrow.textContent = 'Más reciente';
  const title = document.createElement('h3');
  title.textContent = 'Última tarjeta enviada';
  const copy = document.createElement('p');
  copy.textContent = 'Toca la imagen para verla completa.';
  const details = document.createElement('dl');
  addDetail(details, 'Fecha', formatCardDate(latest));
  if (latest.run_number) addDetail(details, 'Corrida', String(latest.run_number));
  meta.append(eyebrow, title, copy, details);
  latestCard.append(figure, meta);
  elements.archiveContent.append(latestCard);

  if (history.length) {
    const heading = document.createElement('h3');
    heading.className = 'gallery-heading';
    heading.textContent = 'Historial de tarjetas';
    const gallery = document.createElement('div');
    gallery.className = 'gallery-grid';
    history.forEach((card) => {
      const item = document.createElement('article');
      item.className = 'card gallery-item';
      const itemFigure = document.createElement('figure');
      itemFigure.append(createCardButton(card));
      const caption = document.createElement('figcaption');
      caption.textContent = formatCardDate(card);
      itemFigure.append(caption);
      item.append(itemFigure);
      gallery.append(item);
    });
    elements.archiveContent.append(heading, gallery);
  }
}

async function loadArchive() {
  try {
    const data = await fetchJsonWithTimeout('archive/cards.json', {
      cache: 'no-cache',
      headers: { Accept: 'application/json' }
    });
    renderArchive(Array.isArray(data?.cards) ? data.cards : []);
  } catch (_) {
    elements.archiveContent.innerHTML =
      '<div class="card archive-empty"><h3>No se pudo cargar el archivo</h3>' +
      '<p>El monitor del clima sigue funcionando. Intenta recargar la página en unos minutos.</p></div>';
  }
}

elements.themeToggle.addEventListener('click', () => {
  const next = document.documentElement.dataset.theme === 'dark' ? 'light' : 'dark';
  setTheme(next, true);
});

elements.whatsappCardButton.addEventListener('click', generateWhatsAppCard);
elements.shareButton.addEventListener('click', shareGeneratedCard);
elements.downloadShareButton.addEventListener('click', () => {
  downloadGeneratedCard();
  elements.shareStatus.textContent = 'Tarjeta PNG descargada.';
});
elements.closeShareButton.addEventListener('click', () => elements.shareDialog.close());
elements.closeShareActionButton.addEventListener('click', () => elements.shareDialog.close());
elements.shareDialog.addEventListener('click', (event) => {
  const rect = elements.shareDialog.getBoundingClientRect();
  const clickedOutside =
    event.clientX < rect.left || event.clientX > rect.right ||
    event.clientY < rect.top || event.clientY > rect.bottom;
  if (clickedOutside) elements.shareDialog.close();
});

elements.dialogClose.addEventListener('click', () => elements.dialog.close());
elements.dialog.addEventListener('click', (event) => {
  const rect = elements.dialog.getBoundingClientRect();
  const clickedOutside =
    event.clientX < rect.left || event.clientX > rect.right ||
    event.clientY < rect.top || event.clientY > rect.bottom;
  if (clickedOutside) elements.dialog.close();
});

document.addEventListener('visibilitychange', () => {
  if (document.visibilityState === 'visible') {
    refreshWeather();
    if (Date.now() - lastInterpretationAttemptAt >= CACHE_TTL_MS) {
      loadInterpretation();
    }
  }
});

window.addEventListener('online', () => {
  refreshWeather();
  loadInterpretation();
});

window.setInterval(() => {
  if (document.visibilityState !== 'visible') return;
  refreshWeather();
  if (Date.now() - lastInterpretationAttemptAt >= CACHE_TTL_MS) {
    loadInterpretation();
  }
}, 60 * 1000);

setTheme(document.documentElement.dataset.theme || 'light');
if (weatherCache?.data) {
  renderWeather(weatherCache.data);
  const age = Date.now() - weatherCache.fetchedAt;
  if (age < CACHE_TTL_MS) {
    setStatus('ok', 'Datos recientes · actualización automática cada 10 minutos.', weatherCache);
  } else {
    setStatus('', 'Mostrando el último dato guardado mientras se actualiza automáticamente.', weatherCache);
  }
}
refreshWeather();
loadInterpretation();
loadArchive();
