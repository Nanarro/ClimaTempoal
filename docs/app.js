'use strict';

const WEATHER_CACHE_KEY = 'climatempoal-weather-cache-v2';
const THEME_KEY = 'climatempoal-theme';
const THEME_BEFORE_SECRET_KEY = 'climatempoal-theme-before-aero';
const CACHE_TTL_MS = 10 * 60 * 1000;
const INTERPRETATION_MAX_AGE_MS = 6 * 60 * 60 * 1000;
const SITE_URL = 'https://nanarro.github.io/ClimaTempoal/';
const FETCH_TIMEOUT_MS = 12000;
const TIME_ZONE = 'America/Mexico_City';

const elements = {
  themeToggle: document.querySelector('#theme-toggle'),
  themeLabel: document.querySelector('#theme-label'),
  themeToast: document.querySelector('#theme-toast'),
  brandLogoWrap: document.querySelector('.brand-logo-wrap'),
  managerName: document.querySelector('#manager-name'),
  terminalStatusData: document.querySelector('#terminal-status-data'),
  themeColorMeta: document.querySelector('meta[name="theme-color"]'),
  statusLive: document.querySelector('#status-live'),
  weatherEffects: document.querySelector('#weather-effects'),
  currentDataTime: document.querySelector('#current-data-time'),
  notice: document.querySelector('#weather-notice'),
  currentPanel: document.querySelector('#current-panel'),
  currentPhoto: document.querySelector('#current-photo'),
  currentTemp: document.querySelector('#current-temp'),
  currentCondition: document.querySelector('#current-condition'),
  currentFeels: document.querySelector('#current-feels'),
  currentSummary: document.querySelector('#current-summary'),
  summarySource: document.querySelector('#summary-source'),
  whatsappCardButton: document.querySelector('#whatsapp-card-button'),
  sunCard: document.querySelector('#sun-card'),
  sunEyebrow: document.querySelector('#sun-eyebrow'),
  sunTitle: document.querySelector('#sol-title'),
  sunIntro: document.querySelector('#sun-intro'),
  sunLeftIcon: document.querySelector('#sun-left-icon'),
  sunLeftLabel: document.querySelector('#sun-left-label'),
  sunLeftTime: document.querySelector('#sun-left-time'),
  sunRightIcon: document.querySelector('#sun-right-icon'),
  sunRightLabel: document.querySelector('#sun-right-label'),
  sunRightTime: document.querySelector('#sun-right-time'),
  sunArc: document.querySelector('#sun-arc'),
  sunArcProgress: document.querySelector('#sun-arc-progress'),
  sunMarker: document.querySelector('#sun-marker'),
  sunStatus: document.querySelector('#sun-status'),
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
  todayBlocks: document.querySelector('#today-blocks'),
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
let latestEnsembleData = weatherCache?.ensemble || null;
let localSummaryText = 'Estamos consultando la información más reciente disponible.';
let interpretation = null;
let lastInterpretationAttemptAt = 0;
let generatedShareCard = null;
let latestSunrise = null;
let latestSunset = null;
let latestNextSunrise = null;
let latestDataDate = null;
let lastNormalTheme = 'light';
let brandLogoTapTimes = [];
let managerNameTapTimes = [];
let themeToastTimer = null;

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


const NIGHT_PHOTO_MAP = {
  tormenta: 'noche_tormenta',
  frente_frio: 'noche_frente_frio',
  chubascos: 'noche_chubascos',
  niebla: 'noche_niebla',
  nublado: 'noche_nublado',
  parcialmente_nublado: 'noche_nublado',
  despejado: 'noche_despejado',
  soleado: 'noche_despejado',
  calor: 'noche_despejado',
  calor_extremo: 'noche_despejado',
  viento: 'noche_nublado',
  sequia: 'noche_despejado',
  lluvia: 'noche_chubascos',
  llovizna: 'noche_chubascos'
};

const TEMPERATURE_STOPS = [
  [8, [47, 128, 237]],
  [14, [78, 168, 222]],
  [20, [86, 204, 172]],
  [24, [111, 207, 151]],
  [27, [242, 201, 76]],
  [30, [242, 153, 74]],
  [34, [235, 87, 87]],
  [38, [200, 30, 58]]
];

function temperatureColor(value) {
  if (!isFiniteNumber(value)) return '#9fb3c8';
  const stops = TEMPERATURE_STOPS;
  if (value <= stops[0][0]) return `rgb(${stops[0][1].join(', ')})`;
  for (let index = 1; index < stops.length; index += 1) {
    const [upperTemp, upperColor] = stops[index];
    if (value <= upperTemp) {
      const [lowerTemp, lowerColor] = stops[index - 1];
      const ratio = (value - lowerTemp) / (upperTemp - lowerTemp);
      const color = lowerColor.map((channel, channelIndex) =>
        Math.round(channel + (upperColor[channelIndex] - channel) * ratio));
      return `rgb(${color.join(', ')})`;
    }
  }
  return `rgb(${stops[stops.length - 1][1].join(', ')})`;
}

function applyTemperatureStyle(element, value, useGradient = false) {
  const color = temperatureColor(value);
  element.style.color = color;
  element.style.backgroundImage = '';
  element.style.webkitTextFillColor = '';
  element.style.filter = '';
  element.classList.remove('temp-gradient');
  if (!isFiniteNumber(value)) return;
  if (useGradient) {
    element.classList.add('temp-gradient');
    element.style.backgroundImage =
      `linear-gradient(92deg, ${temperatureColor(value - 3)}, ${color} 52%, ${temperatureColor(value + 3)})`;
    element.style.webkitTextFillColor = 'transparent';
  }
  if (value <= 14 || value >= 34) {
    element.style.filter = `drop-shadow(0 0 7px ${color})`;
  }
}

function rainColor(probability, fallback = '#ffffff') {
  if (!isFiniteNumber(probability)) return fallback;
  if (probability >= 70) return '#eb5757';
  if (probability >= 50) return '#f2994a';
  if (probability >= 20) return '#f2c94c';
  return fallback;
}

function average(values) {
  const valid = values.filter(isFiniteNumber);
  return valid.length ? valid.reduce((sum, value) => sum + value, 0) / valid.length : null;
}

function dominantValue(values) {
  const counts = new Map();
  values.filter((value) => value !== null && value !== undefined).forEach((value) => {
    counts.set(value, (counts.get(value) || 0) + 1);
  });
  let best = null;
  let bestCount = -1;
  counts.forEach((count, value) => {
    if (count > bestCount) {
      best = value;
      bestCount = count;
    }
  });
  return best;
}

function windSector(degrees) {
  if (!isFiniteNumber(degrees)) return null;
  const sectors = ['NORTE', 'NORESTE', 'ESTE', 'SURESTE', 'SUR', 'SUROESTE', 'OESTE', 'NOROESTE'];
  return sectors[Math.floor((((degrees % 360) + 360) % 360 + 22.5) / 45) % 8];
}

function shortWindDirection(sector) {
  return {
    NORTE: 'N', NORESTE: 'NE', ESTE: 'E', SURESTE: 'SE',
    SUR: 'S', SUROESTE: 'SO', OESTE: 'O', NOROESTE: 'NO'
  }[sector] || '—';
}

// Misma prioridad que formato.condicion_bloque en la tarjeta de Telegram:
// la foto y la etiqueta salen de una sola condición y no se contradicen.
function conditionFromSummary(summary) {
  const code = summary.code;
  const probability = summary.rainProbability || 0;
  if ([95, 96, 99].includes(code)) return 'tormenta';
  if ([45, 48].includes(code)) return 'niebla';
  if ([51, 53, 55].includes(code)) return 'llovizna';
  if ([61, 63, 65].includes(code)) return 'lluvia';
  if (isFiniteNumber(summary.windMax) && summary.windMax >= 50) return 'frente_frio';
  if (isFiniteNumber(summary.tempMax) && summary.tempMax >= 40) return 'calor_extremo';
  if (probability >= 60) return 'chubascos';
  if (isFiniteNumber(summary.rain7d) && summary.rain7d < 2 &&
      isFiniteNumber(summary.tempMax) && summary.tempMax >= 32) return 'sequia';
  if (isFiniteNumber(summary.tempMax) && summary.tempMax >= 35) return 'calor';
  if (isFiniteNumber(summary.windMax) && summary.windMax >= 30) return 'viento';
  if (code === 3 || (isFiniteNumber(summary.cloud) && summary.cloud >= 75)) return 'nublado';
  if (code === 2 || (isFiniteNumber(summary.cloud) && summary.cloud >= 50)) return 'parcialmente_nublado';
  if (probability >= 30) return 'chubascos';
  if (isFiniteNumber(summary.tempMean) && summary.tempMean >= 28 &&
      (summary.cloud ?? 100) <= 40) return 'soleado';
  return 'despejado';
}

function labelFromSummary(summary) {
  if ([45, 48].includes(summary.code)) return 'NIEBLA';
  if ([51, 53, 55].includes(summary.code)) return 'LLOVIZNA';
  if ([61, 63, 65].includes(summary.code)) return 'LLUVIA';
  const probability = summary.rainProbability || 0;
  const rainMm = summary.rainMm || 0;
  if (rainMm >= 10 || probability >= 80) return rainMm >= 10 ? 'LLUVIAS FUERTES' : 'LLUVIAS';
  if (probability >= 60) return 'POSIBLES LLUVIAS';
  if (summary.windDirection === 'NORTE') {
    if ((summary.windMax || 0) >= 40) return 'NORTE FUERTE';
    if ((summary.windMax || 0) >= 20) return 'NORTE MODERADO';
    if ((summary.windMax || 0) >= 10) return 'NORTE LIGERO';
  }
  return {
    tormenta: 'TORMENTA',
    nublado: 'NUBLADO',
    parcialmente_nublado: 'PARCIALMENTE NUBLADO',
    despejado: 'DESPEJADO',
    soleado: 'DESPEJADO',
    chubascos: 'POSIBLES LLUVIAS',
    viento: 'VIENTO FUERTE',
    frente_frio: 'VIENTO FUERTE',
    calor: 'CALUROSO',
    calor_extremo: 'CALUROSO',
    sequia: 'DESPEJADO'
  }[conditionFromSummary(summary)] || 'PARCIALMENTE NUBLADO';
}

function photoForSummary(summary, isNight = false) {
  let condition = conditionFromSummary(summary);
  if (condition === 'parcialmente_nublado') condition = 'nublado';
  if (isNight) condition = NIGHT_PHOTO_MAP[condition] || condition;
  return `assets/fondos/${condition}.jpg`;
}

function rain7d(data) {
  const values = (data.daily?.precipitation_sum || []).filter(isFiniteNumber);
  return values.length ? values.reduce((sum, value) => sum + value, 0) : null;
}

function currentPhotoSummary(data) {
  const current = data.current || {};
  const daily = data.daily || {};
  const hourly = data.hourly || {};
  const currentHour = typeof current.time === 'string' ? `${current.time.slice(0, 13)}:00` : '';
  const hourIndex = (hourly.time || []).indexOf(currentHour);
  return {
    code: current.weather_code,
    rainProbability: hourIndex >= 0
      ? hourly.precipitation_probability?.[hourIndex]
      : daily.precipitation_probability_max?.[0],
    rainMm: current.precipitation,
    tempMean: current.temperature_2m,
    tempMax: daily.temperature_2m_max?.[0],
    windMax: Math.max(
      isFiniteNumber(current.wind_speed_10m) ? current.wind_speed_10m : 0,
      isFiniteNumber(current.wind_gusts_10m) ? current.wind_gusts_10m : 0
    ),
    windDirection: windSector(current.wind_direction_10m),
    cloud: current.cloud_cover,
    rain7d: rain7d(data)
  };
}

function standardDeviation(values) {
  const valid = values.filter(isFiniteNumber);
  if (valid.length < 2) return 0;
  const mean = average(valid);
  return Math.sqrt(
    valid.reduce((sum, value) => sum + (value - mean) ** 2, 0) / valid.length
  );
}

// Igual que formato.extraer_ensemble_bloque en el bot de Telegram:
// un miembro dice que llueve si acumula más de 0.1 mm en el bloque.
function extractEnsembleBlock(ensemble, startHour, endHour, today) {
  const hourly = ensemble?.hourly || {};
  const times = Array.isArray(hourly.time) ? hourly.time : [];
  if (!today || !times.length) return null;

  const indices = times
    .map((time, index) => ({ time, index }))
    .filter(({ time }) => typeof time === 'string' &&
      time.slice(0, 10) === today &&
      Number(time.slice(11, 13)) >= startHour &&
      Number(time.slice(11, 13)) < endHour)
    .map(({ index }) => index);
  if (!indices.length) return null;

  const temperatureKeys = Object.keys(hourly)
    .filter((key) => key.startsWith('temperature_2m_member'))
    .sort();
  const memberTempMeans = [];
  let membersWithRain = 0;
  let membersWithStrongRain = 0;
  let memberCount = 0;

  temperatureKeys.forEach((temperatureKey) => {
    const suffix = temperatureKey.slice('temperature_2m'.length);
    const precipitationKey = `precipitation${suffix}`;
    const temperatures = indices
      .map((index) => hourly[temperatureKey]?.[index])
      .filter(isFiniteNumber);
    const precipitations = indices
      .map((index) => hourly[precipitationKey]?.[index])
      .filter(isFiniteNumber);
    if (!temperatures.length || !precipitations.length) return;

    memberTempMeans.push(average(temperatures));
    const accumulatedRain = precipitations.reduce((sum, value) => sum + value, 0);
    if (accumulatedRain > 0.1) membersWithRain += 1;
    if (accumulatedRain > 10) membersWithStrongRain += 1;
    memberCount += 1;
  });

  if (!memberCount) return null;
  return {
    rainProbabilityEnsemble: Math.round(100 * membersWithRain / memberCount),
    strongRainProbabilityEnsemble: Math.round(
      100 * membersWithStrongRain / memberCount
    ),
    tempMeanEnsemble: Math.round(average(memberTempMeans) * 10) / 10,
    tempSpread: Math.round(standardDeviation(memberTempMeans) * 10) / 10,
    ensembleMembers: memberCount
  };
}

function summarizeTodayBlock(data, startHour, endHour, ensemble = latestEnsembleData) {
  const hourly = data.hourly || {};
  const daily = data.daily || {};
  const today = daily.time?.[0];
  const indices = (hourly.time || [])
    .map((time, index) => ({ time, index }))
    .filter(({ time }) => typeof time === 'string' &&
      time.slice(0, 10) === today &&
      Number(time.slice(11, 13)) >= startHour &&
      Number(time.slice(11, 13)) < endHour)
    .map(({ index }) => index);
  const values = (key) => indices
    .map((index) => hourly[key]?.[index])
    .filter((value) => value !== null && value !== undefined);
  const temps = values('temperature_2m').filter(isFiniteNumber);
  const feels = values('apparent_temperature').filter(isFiniteNumber);
  const probabilities = values('precipitation_probability').filter(isFiniteNumber);
  const rain = values('precipitation').filter(isFiniteNumber);
  const winds = values('wind_speed_10m').filter(isFiniteNumber);
  const gusts = values('wind_gusts_10m').filter(isFiniteNumber);
  const pressures = values('surface_pressure').filter(isFiniteNumber);
  const clouds = values('cloud_cover').filter(isFiniteNumber);

  if (!temps.length) return null;
  const deterministicRainProbability = probabilities.length
    ? Math.max(...probabilities)
    : null;
  const ensembleSummary = extractEnsembleBlock(ensemble, startHour, endHour, today);
  return {
    code: dominantValue(values('weather_code')),
    tempMean: average(temps),
    feelsMean: average(feels),
    tempMin: Math.min(...temps),
    tempMax: Math.max(...temps),
    rainProbability: ensembleSummary
      ? ensembleSummary.rainProbabilityEnsemble
      : deterministicRainProbability,
    rainProbabilityDeterministic: deterministicRainProbability,
    rainProbabilityEnsemble: ensembleSummary?.rainProbabilityEnsemble ?? null,
    strongRainProbabilityEnsemble:
      ensembleSummary?.strongRainProbabilityEnsemble ?? null,
    tempMeanEnsemble: ensembleSummary?.tempMeanEnsemble ?? null,
    tempSpread: ensembleSummary?.tempSpread ?? null,
    ensembleMembers: ensembleSummary?.ensembleMembers ?? null,
    usesEnsemble: Boolean(ensembleSummary),
    rainMm: rain.length ? rain.reduce((sum, value) => sum + value, 0) : 0,
    windMin: winds.length ? Math.min(...winds) : null,
    windMax: winds.length ? Math.max(...winds) : null,
    gustMax: gusts.length ? Math.max(...gusts) : null,
    windDirection: dominantValue(values('wind_direction_10m').map(windSector).filter(Boolean)),
    pressure: average(pressures),
    cloud: average(clouds),
    rain7d: rain7d(data)
  };
}

function renderTodayBlocks(data) {
  const definitions = [
    { name: 'POR LA MAÑANA', hours: '06–12 h', start: 6, end: 12, night: false },
    { name: 'TARDE', hours: '12–18 h', start: 12, end: 18, night: false },
    { name: 'NOCHE', hours: '18–00 h', start: 18, end: 24, night: true }
  ];
  elements.todayBlocks.replaceChildren();

  definitions.forEach((definition) => {
    const summary = summarizeTodayBlock(data, definition.start, definition.end);
    const panel = document.createElement('article');
    panel.className = 'daypart-panel';
    if (!summary) {
      panel.innerHTML = `<div class="daypart-empty"><h3>${definition.name}</h3><p>Sin datos para este momento.</p></div>`;
      elements.todayBlocks.append(panel);
      return;
    }

    const label = labelFromSummary(summary);
    const photo = document.createElement('img');
    photo.className = 'daypart-photo';
    photo.src = photoForSummary(summary, definition.night);
    photo.alt = `Foto de ${label.toLowerCase()} para ${definition.name.toLowerCase()} en Tempoal`;
    photo.loading = 'lazy';
    photo.decoding = 'async';

    const shade = document.createElement('div');
    shade.className = 'daypart-shade';
    shade.setAttribute('aria-hidden', 'true');

    const top = document.createElement('div');
    top.className = 'daypart-top';
    const title = document.createElement('h3');
    title.textContent = definition.name;
    const hours = document.createElement('span');
    hours.textContent = definition.hours;
    top.append(title, hours);

    const main = document.createElement('div');
    main.className = 'daypart-main';
    const temp = document.createElement('p');
    temp.className = 'daypart-temp';
    applyTemperatureStyle(temp, summary.tempMean);
    temp.textContent = formatTemp(summary.tempMean);
    const feels = document.createElement('p');
    feels.className = 'daypart-feels';
    feels.textContent = isFiniteNumber(summary.feelsMean)
      ? `Sensación ${formatTemp(summary.feelsMean)}`
      : 'Sensación —';
    main.append(temp, feels);

    const strip = document.createElement('p');
    strip.className = 'daypart-strip';
    strip.textContent = label;

    const cells = document.createElement('div');
    cells.className = 'daypart-cells';
    const cellData = [
      ['Lluvia', isFiniteNumber(summary.rainProbability)
        ? `${formatNumber(Math.round(summary.rainProbability))}%` : '—',
        rainColor(summary.rainProbability, 'currentColor')],
      ['Viento', isFiniteNumber(summary.windMax)
        ? `${shortWindDirection(summary.windDirection)} ${formatNumber(Math.round(summary.windMax))} km/h` : '—',
        'currentColor'],
      ['Presión', isFiniteNumber(summary.pressure)
        ? `${formatNumber(Math.round(summary.pressure))} hPa` : '—',
        'currentColor']
    ];
    cellData.forEach(([name, value, color]) => {
      const cell = document.createElement('div');
      cell.className = 'daypart-cell';
      const cellName = document.createElement('span');
      cellName.textContent = name;
      const cellValue = document.createElement('strong');
      cellValue.textContent = value;
      cellValue.style.color = color;
      cell.append(cellName, cellValue);
      cells.append(cell);
    });

    panel.append(photo, shade, top, main, strip, cells);
    elements.todayBlocks.append(panel);
  });
}

function showThemeToast(message) {
  if (!elements.themeToast) return;
  elements.themeToast.textContent = message;
  elements.themeToast.hidden = false;
  if (document.documentElement.dataset.theme === 'terminal') {
    elements.themeToast.classList.add('is-visible');
  } else {
    window.requestAnimationFrame(() => elements.themeToast.classList.add('is-visible'));
  }
  window.clearTimeout(themeToastTimer);
  themeToastTimer = window.setTimeout(() => {
    elements.themeToast.classList.remove('is-visible');
    window.setTimeout(() => { elements.themeToast.hidden = true; },
      document.documentElement.dataset.theme === 'terminal' ? 0 : 240);
  }, 3200);
}

function updateTerminalStatusData(isoTime) {
  if (!elements.terminalStatusData) return;
  elements.terminalStatusData.textContent = isoTime
    ? `[DATO ${timeFromIso(isoTime)}]`
    : '[DATO --:--]';
}

function isTerminalTheme() {
  return document.documentElement.dataset.theme === 'terminal';
}

function setTheme(theme, save = false) {
  const nextTheme = ['aero', 'terminal', 'dark'].includes(theme) ? theme : 'light';
  const currentTheme = document.documentElement.dataset.theme;
  const isSecretTheme = nextTheme === 'aero' || nextTheme === 'terminal';
  if (isSecretTheme && (currentTheme === 'light' || currentTheme === 'dark')) {
    lastNormalTheme = currentTheme;
    try { localStorage.setItem(THEME_BEFORE_SECRET_KEY, lastNormalTheme); } catch (_) { /* Sin persistencia del regreso. */ }
  } else if (nextTheme === 'light' || nextTheme === 'dark') {
    lastNormalTheme = nextTheme;
  }
  document.documentElement.dataset.theme = nextTheme;
  if (nextTheme === 'terminal') {
    clearAmbientTimers();
    if (ambientBurstActive) stopAmbientBurst(false);
    if (elements.weatherEffects) elements.weatherEffects.style.opacity = '0';
  }
  const isDark = nextTheme === 'dark';
  const exitTheme = lastNormalTheme === 'dark' ? 'dark' : 'light';
  elements.themeToggle.setAttribute('aria-pressed', String(isDark));
  elements.themeToggle.setAttribute(
    'aria-label',
    isSecretTheme
      ? `Salir del tema oculto y activar tema ${exitTheme === 'dark' ? 'oscuro' : 'claro'}`
      : (isDark ? 'Activar tema claro' : 'Activar tema oscuro')
  );
  elements.themeLabel.textContent = isSecretTheme
    ? (exitTheme === 'dark' ? 'Oscuro' : 'Claro')
    : (isDark ? 'Claro' : 'Oscuro');
  if (elements.themeColorMeta) {
    elements.themeColorMeta.setAttribute(
      'content',
      nextTheme === 'terminal' ? '#0000a8'
        : (nextTheme === 'aero' ? '#38bdf8' : (isDark ? '#0b1526' : '#ffffff'))
    );
  }
  if (save) {
    try { localStorage.setItem(THEME_KEY, nextTheme); } catch (_) { /* El tema sigue activo en esta visita. */ }
  }
}

function activateAeroTheme() {
  if (document.documentElement.dataset.theme === 'aero') return;
  setTheme('aero', true);
  showThemeToast('Tema oculto: Frutiger Aero');
}

function activateTerminalTheme() {
  if (document.documentElement.dataset.theme === 'terminal') return;
  setTheme('terminal', true);
  showThemeToast('MODO TERMINAL // ACCESO CONCEDIDO');
}

function tempoalTodayDateString() {
  return new Intl.DateTimeFormat('en-CA', {
    timeZone: TIME_ZONE,
    year: 'numeric',
    month: '2-digit',
    day: '2-digit'
  }).format(new Date());
}

function weatherDataDateString(data) {
  const dailyDate = typeof data?.daily?.time?.[0] === 'string' ? data.daily.time[0] : '';
  if (dailyDate) return dailyDate;
  const currentTime = typeof data?.current?.time === 'string' ? data.current.time : '';
  return currentTime ? currentTime.slice(0, 10) : '';
}

function isFreshWeatherData(data) {
  const date = weatherDataDateString(data);
  if (!date) return false;
  const currentDate = typeof data?.current?.time === 'string' ? data.current.time.slice(0, 10) : '';
  const today = tempoalTodayDateString();
  if (date !== today) return false;
  if (currentDate && currentDate !== today) return false;
  return true;
}

function readWeatherCache() {
  try {
    const raw = localStorage.getItem(WEATHER_CACHE_KEY);
    if (!raw) return null;
    const parsed = JSON.parse(raw);
    if (!parsed || !isFiniteNumber(parsed.fetchedAt) || !parsed.data?.current) return null;
    // Un caché de otro día no se presenta como si fuera de hoy.
    if (!isFreshWeatherData(parsed.data)) return null;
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
  elements.statusLive.textContent = text;
  updateTerminalStatusData(cache?.data?.current?.time);
  if (cache?.data?.current?.time) {
    elements.currentDataTime.textContent =
      `Dato de las ${timeFromIso(cache.data.current.time)} · se renueva cada 10 minutos`;
  } else {
    elements.currentDataTime.textContent = 'Se renueva cada 10 minutos';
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

function localIsoTimestamp(value) {
  if (typeof value !== 'string') return null;
  const match = value.match(/^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2})(?::(\d{2}))?/);
  if (!match) return null;
  return Date.UTC(
    Number(match[1]), Number(match[2]) - 1, Number(match[3]),
    Number(match[4]), Number(match[5]), Number(match[6] || 0)
  );
}

function tempoalNowTimestamp() {
  const parts = new Intl.DateTimeFormat('en-CA', {
    timeZone: TIME_ZONE,
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
    hourCycle: 'h23'
  }).formatToParts(new Date());
  const values = Object.fromEntries(parts.map((part) => [part.type, Number(part.value)]));
  return Date.UTC(
    values.year, values.month - 1, values.day,
    values.hour % 24, values.minute, values.second
  );
}

function formatSunDuration(milliseconds) {
  const totalMinutes = Math.max(1, Math.round(milliseconds / 60000));
  const hours = Math.floor(totalMinutes / 60);
  const minutes = totalMinutes % 60;
  if (!hours) return `${minutes} min`;
  return minutes ? `${hours} h ${minutes} min` : `${hours} h`;
}

function sunArcState(now, sunriseIso, sunsetIso, nextSunriseIso, dataDateString = null) {
  const dayText = {
    eyebrow: 'El sol de hoy',
    title: 'Su camino sobre Tempoal',
    intro: 'De que sale a que se mete, así va el día.'
  };
  const sunrise = localIsoTimestamp(sunriseIso);
  const sunset = localIsoTimestamp(sunsetIso);

  if (sunrise === null || sunset === null || sunset <= sunrise) {
    return {
      ...dayText,
      mode: 'day',
      progress: 0,
      status: 'Estamos esperando la hora del amanecer y el atardecer.',
      leftLabel: 'Amanecer',
      leftTime: timeFromIso(sunriseIso),
      rightLabel: 'Atardecer',
      rightTime: timeFromIso(sunsetIso),
      ariaLabel: 'Arco del sol. Estamos esperando la hora del amanecer y el atardecer.'
    };
  }

  // Si los datos no son de hoy, el arco no puede afirmar nada sobre
  // “ahora”: no se satura el progreso ni se inventa un tiempo restante.
  if (dataDateString && dataDateString !== tempoalTodayDateString()) {
    return {
      ...dayText,
      mode: 'day',
      progress: 0,
      status: `Estos datos son del ${dataDateString}; estamos actualizando el clima de hoy.`,
      leftLabel: 'Amanecer',
      leftTime: timeFromIso(sunriseIso),
      rightLabel: 'Atardecer',
      rightTime: timeFromIso(sunsetIso),
      ariaLabel: `Arco del sol. Datos del ${dataDateString}; estamos actualizando el clima de hoy.`
    };
  }

  if (now >= sunrise && now < sunset) {
    const progress = Math.min(1, Math.max(0, (now - sunrise) / (sunset - sunrise)));
    const remaining = formatSunDuration(sunset - now);
    const remainingVerb = Math.round((sunset - now) / 60000) === 1 ? 'falta' : 'faltan';
    let status;
    if (progress < 0.12) {
      status = 'Ya amaneció; el sol apenas va saliendo.';
    } else if (progress < 0.38) {
      status = 'El sol va subiendo sobre Tempoal.';
    } else if (progress <= 0.62) {
      status = 'El sol va a mitad del camino.';
    } else if (progress < 0.88) {
      status = `El sol ya va bajando; ${remainingVerb} ${remaining} para que se meta.`;
    } else {
      status = `${remainingVerb === 'falta' ? 'Falta' : 'Faltan'} ${remaining} para que se meta el sol.`;
    }
    return {
      ...dayText,
      mode: 'day',
      progress,
      status,
      leftLabel: 'Amanecer',
      leftTime: timeFromIso(sunriseIso),
      rightLabel: 'Atardecer',
      rightTime: timeFromIso(sunsetIso),
      ariaLabel:
        `Arco del sol en Tempoal. Amanecer ${timeFromIso(sunriseIso)}, ` +
        `atardecer ${timeFromIso(sunsetIso)}. ${status}`
    };
  }

  // Noche: el arco se recorre al contrario, del atardecer al próximo amanecer.
  // Si falta un extremo real, solo se estima para ubicar la luna; no se muestra
  // esa hora estimada como si fuera un dato.
  const estimatedNightMs = 24 * 60 * 60000 - (sunset - sunrise);
  const nextSunrise = localIsoTimestamp(nextSunriseIso);
  let nightStart;
  let nightEnd;
  let leftTime;
  let rightTime;
  let endIsReal;

  if (now >= sunset) {
    nightStart = sunset;
    endIsReal = nextSunrise !== null && nextSunrise > sunset;
    nightEnd = endIsReal ? nextSunrise : sunset + estimatedNightMs;
    leftTime = timeFromIso(sunsetIso);
    rightTime = endIsReal ? timeFromIso(nextSunriseIso) : '—';
  } else {
    nightEnd = sunrise;
    nightStart = sunrise - estimatedNightMs;
    endIsReal = true;
    leftTime = '—';
    rightTime = timeFromIso(sunriseIso);
  }

  // Si el amanecer que cierra la noche ya pasó, el dato está viejo:
  // no se muestra el progreso saturado ni “menos de un minuto”.
  if (nightEnd <= now) {
    return {
      ...dayText,
      mode: 'day',
      progress: 0,
      status: 'Estos datos ya no corresponden a hoy; estamos actualizando el clima.',
      leftLabel: 'Amanecer',
      leftTime: timeFromIso(sunriseIso),
      rightLabel: 'Atardecer',
      rightTime: timeFromIso(sunsetIso),
      ariaLabel: 'Arco del sol. Datos desactualizados; estamos actualizando el clima.'
    };
  }

  const progress = Math.min(1, Math.max(0, (now - nightStart) / (nightEnd - nightStart)));
  const remaining = formatSunDuration(nightEnd - now);
  const remainingVerb = Math.round((nightEnd - now) / 60000) === 1 ? 'falta' : 'faltan';
  let status;
  if (progress < 0.08) {
    status = 'Ya se metió el sol; la lunita apenas va saliendo.';
  } else if (progress < 0.38) {
    status = 'La lunita va subiendo sobre Tempoal.';
  } else if (progress <= 0.62) {
    status = 'La lunita va a mitad de su camino hacia el amanecer.';
  } else if (progress < 0.88) {
    status = endIsReal
      ? `Ya va de bajada, rumbo al amanecer; ${remainingVerb} ${remaining} para que amanezca.`
      : 'Ya va de bajada, rumbo al amanecer.';
  } else if (endIsReal) {
    status = `${remainingVerb === 'falta' ? 'Falta' : 'Faltan'} ${remaining} para que amanezca.`;
  } else {
    status = 'La lunita ya va llegando al final de su camino.';
  }

  const leftAria = leftTime === '—' ? 'hora del atardecer no disponible' : `atardecer ${leftTime}`;
  const rightAria = rightTime === '—' ? 'hora del amanecer no disponible' : `amanecer ${rightTime}`;
  return {
    eyebrow: 'La luna de esta noche',
    title: 'Su camino hacia el amanecer',
    intro: 'De que se mete el sol a que vuelve a salir, así va la noche.',
    mode: 'night',
    progress,
    status,
    leftLabel: 'Atardecer',
    leftTime,
    rightLabel: 'Amanecer',
    rightTime,
    ariaLabel: `Arco de la luna en Tempoal. ${leftAria}, ${rightAria}. ${status}`
  };
}

const SUNRISE_ICON =
  '<path d="M4 18h16M6 18a6 6 0 0 1 12 0M12 5V2M5.6 8.6 3.8 6.8M18.4 8.6l1.8-1.8" fill="none"></path>';
const SUNSET_ICON =
  '<path d="M4 18h16M6 18a6 6 0 0 1 12 0M12 2v3M5.6 6.8l1.8 1.8M18.4 6.8l-1.8 1.8" fill="none"></path>';

function updateSunArc(
  sunriseIso = latestSunrise,
  sunsetIso = latestSunset,
  nextSunriseIso = latestNextSunrise,
  dataDateString = latestDataDate
) {
  latestSunrise = sunriseIso || null;
  latestSunset = sunsetIso || null;
  latestNextSunrise = nextSunriseIso || null;
  latestDataDate = dataDateString || null;

  const state = sunArcState(
    tempoalNowTimestamp(), latestSunrise, latestSunset, latestNextSunrise, latestDataDate
  );
  const angle = Math.PI * (1 - state.progress);
  const markerX = 160 + 124 * Math.cos(angle);
  const markerY = 148 - 124 * Math.sin(angle);

  elements.sunCard.classList.toggle('is-night', state.mode === 'night');
  elements.sunEyebrow.textContent = state.eyebrow;
  elements.sunTitle.textContent = state.title;
  elements.sunIntro.textContent = state.intro;
  elements.sunLeftLabel.textContent = state.leftLabel;
  elements.sunLeftTime.textContent = state.leftTime;
  elements.sunRightLabel.textContent = state.rightLabel;
  elements.sunRightTime.textContent = state.rightTime;
  elements.sunLeftIcon.innerHTML = state.mode === 'night' ? SUNSET_ICON : SUNRISE_ICON;
  elements.sunRightIcon.innerHTML = state.mode === 'night' ? SUNRISE_ICON : SUNSET_ICON;
  elements.sunArcProgress.style.strokeDasharray = `${(state.progress * 100).toFixed(1)} 100`;
  elements.sunMarker.setAttribute(
    'transform',
    `translate(${markerX.toFixed(1)} ${markerY.toFixed(1)})`
  );
  elements.sunStatus.textContent = state.status;
  elements.sunArc.setAttribute('aria-label', state.ariaLabel);
}

/* Efectos ambientales breves según el clima actual.
   Una sola ráfaga de canvas por vez; entre ráfagas no corre rAF ni animación. */
const AMBIENT_FORCED_EFFECT = (() => {
  const requested = new URLSearchParams(window.location.search).get('efecto');
  return ['nieve', 'viento', 'nubes', 'gotas', 'calor', 'niebla'].includes(requested)
    ? requested
    : null;
})();
const ambientReducedMotion = window.matchMedia('(prefers-reduced-motion: reduce)');
let ambientCurrent = null;
let ambientParticles = [];
let ambientBurstActive = false;
let ambientBurstType = null;
let ambientBurstStartedAt = 0;
let ambientBurstDuration = 0;
let ambientLastFrameAt = 0;
let ambientLastBurstAt = 0;
let ambientRaf = null;
let ambientInitialTimer = null;
let ambientRepeatTimer = null;
let ambientInitialDone = false;
let ambientCanvasWidth = 0;
let ambientCanvasHeight = 0;
let ambientScrollAnchorY = window.scrollY;
let ambientScrollAnchorAt = performance.now();

function ambientEffectForCurrent(current) {
  if (!current) return null;
  const code = current.weather_code;
  const temp = current.temperature_2m;
  const feels = current.apparent_temperature;
  const cloud = current.cloud_cover;
  const wind = current.wind_speed_10m;
  const gusts = current.wind_gusts_10m;
  const precipitation = Math.max(
    isFiniteNumber(current.precipitation) ? current.precipitation : 0,
    isFiniteNumber(current.rain) ? current.rain : 0,
    isFiniteNumber(current.showers) ? current.showers : 0
  );
  const rainCodes = [51, 53, 55, 56, 57, 61, 63, 65, 66, 67, 80, 81, 82, 95, 96, 99];
  const snowCodes = [71, 73, 75, 77, 85, 86];

  if (rainCodes.includes(code) || precipitation > 0.05) return 'gotas';
  if (code === 45 || code === 48) return 'niebla';
  if (snowCodes.includes(code) ||
      (isFiniteNumber(temp) && temp <= 14) ||
      (isFiniteNumber(feels) && feels <= 13)) return 'nieve';

  const direction = isFiniteNumber(current.wind_direction_10m)
    ? ((current.wind_direction_10m % 360) + 360) % 360
    : null;
  const northWind = direction !== null && (direction <= 45 || direction >= 315);
  if ((isFiniteNumber(gusts) && gusts >= 40) ||
      (isFiniteNumber(wind) && wind >= 28 && northWind)) return 'viento';

  if ((isFiniteNumber(temp) && temp >= 35) ||
      (isFiniteNumber(feels) && feels >= 38)) return 'calor';
  if (isFiniteNumber(cloud) && cloud >= 75) return 'nubes';
  return null;
}

function ambientRandom(min, max) {
  return min + Math.random() * (max - min);
}

function isSunCardVisible() {
  const rect = elements.sunCard?.getBoundingClientRect();
  if (!rect) return false;
  return rect.bottom > 0 && rect.top < window.innerHeight;
}

function resizeAmbientCanvas() {
  const canvas = elements.weatherEffects;
  if (!canvas || !canvas.parentElement) return false;
  const rect = canvas.parentElement.getBoundingClientRect();
  if (rect.width < 10 || rect.height < 10) return false;
  const dpr = Math.min(window.devicePixelRatio || 1, 1.5);
  ambientCanvasWidth = rect.width;
  ambientCanvasHeight = rect.height;
  canvas.width = Math.round(ambientCanvasWidth * dpr);
  canvas.height = Math.round(ambientCanvasHeight * dpr);
  const ctx = canvas.getContext('2d');
  if (!ctx) return false;
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  return true;
}

function createAmbientParticles(type) {
  const w = ambientCanvasWidth;
  const h = ambientCanvasHeight;
  const counts = {
    nieve: Math.max(24, Math.min(45, Math.round(w / 28))),
    gotas: Math.max(24, Math.min(45, Math.round(w / 30))),
    nubes: 7,
    viento: 14,
    niebla: 6,
    calor: 5
  };
  const count = counts[type] || 0;
  ambientParticles = Array.from({ length: count }, () => {
    if (type === 'nieve') {
      return {
        x: ambientRandom(0, w), y: ambientRandom(-h, h),
        r: ambientRandom(1.1, 3.2), vy: ambientRandom(20, 44),
        phase: ambientRandom(0, Math.PI * 2), sway: ambientRandom(5, 13)
      };
    }
    if (type === 'gotas') {
      return {
        x: ambientRandom(0, w + 80), y: ambientRandom(-h, h),
        len: ambientRandom(10, 18), vy: ambientRandom(430, 650)
      };
    }
    if (type === 'nubes') {
      return {
        x: ambientRandom(-160, w), y: ambientRandom(h * 0.06, h * 0.38),
        scale: ambientRandom(0.65, 1.25), vx: ambientRandom(7, 16),
        alpha: ambientRandom(0.1, 0.18)
      };
    }
    if (type === 'viento') {
      return {
        x: ambientRandom(-220, w), y: ambientRandom(h * 0.08, h * 0.88),
        len: ambientRandom(75, 175), vx: ambientRandom(270, 530),
        phase: ambientRandom(0, Math.PI * 2), amp: ambientRandom(5, 13)
      };
    }
    if (type === 'niebla') {
      return {
        x: ambientRandom(-w * 0.25, w), y: ambientRandom(h * 0.18, h * 0.92),
        rx: ambientRandom(w * 0.28, w * 0.46), ry: ambientRandom(22, 46),
        vx: ambientRandom(5, 13), alpha: ambientRandom(0.05, 0.1)
      };
    }
    return { offset: Math.random(), speed: ambientRandom(0.1, 0.16) };
  });
}

function clearAmbientTimers() {
  if (ambientInitialTimer !== null) window.clearTimeout(ambientInitialTimer);
  if (ambientRepeatTimer !== null) window.clearTimeout(ambientRepeatTimer);
  ambientInitialTimer = null;
  ambientRepeatTimer = null;
}

function stopAmbientBurst(scheduleRepeatAfter = false) {
  if (ambientRaf !== null) window.cancelAnimationFrame(ambientRaf);
  ambientRaf = null;
  ambientBurstActive = false;
  ambientBurstType = null;
  ambientParticles = [];
  const canvas = elements.weatherEffects;
  if (canvas) {
    const ctx = canvas.getContext('2d');
    if (ctx) ctx.clearRect(0, 0, ambientCanvasWidth, ambientCanvasHeight);
    canvas.style.opacity = '0';
  }
  if (scheduleRepeatAfter) scheduleAmbientRepeat();
}

function scheduleAmbientInitial(delay = 900) {
  if (isTerminalTheme() || ambientInitialDone || ambientInitialTimer !== null ||
      ambientBurstActive || ambientReducedMotion.matches || document.hidden) return;
  if (ambientRepeatTimer !== null) window.clearTimeout(ambientRepeatTimer);
  ambientRepeatTimer = null;
  ambientInitialTimer = window.setTimeout(() => {
    ambientInitialTimer = null;
    startAmbientBurst(true);
  }, delay);
}

function scheduleAmbientRepeat() {
  if (isTerminalTheme() || !ambientInitialDone || ambientRepeatTimer !== null ||
      ambientBurstActive || ambientReducedMotion.matches || document.hidden ||
      !ambientEffectForCurrent(ambientCurrent)) return;
  ambientRepeatTimer = window.setTimeout(() => {
    ambientRepeatTimer = null;
    startAmbientBurst(false);
  }, ambientRandom(75000, 120000));
}

function updateAmbientEffect(current) {
  ambientCurrent = current || null;
  if (isTerminalTheme()) {
    clearAmbientTimers();
    if (ambientBurstActive) stopAmbientBurst(false);
    return;
  }
  if (ambientReducedMotion.matches || document.hidden) return;
  const type = AMBIENT_FORCED_EFFECT && !ambientInitialDone
    ? AMBIENT_FORCED_EFFECT
    : ambientEffectForCurrent(ambientCurrent);
  if (!type) {
    clearAmbientTimers();
    if (ambientBurstActive) stopAmbientBurst(false);
    return;
  }
  if (!ambientInitialDone) scheduleAmbientInitial(900);
  else scheduleAmbientRepeat();
}

function startAmbientBurst(isInitial = false) {
  if (isTerminalTheme() || ambientBurstActive || ambientReducedMotion.matches ||
      document.hidden || !elements.weatherEffects || !isSunCardVisible()) return false;
  const type = isInitial && AMBIENT_FORCED_EFFECT
    ? AMBIENT_FORCED_EFFECT
    : ambientEffectForCurrent(ambientCurrent);
  if (!type || !resizeAmbientCanvas()) return false;

  clearAmbientTimers();
  ambientBurstType = type;
  createAmbientParticles(type);
  ambientBurstActive = true;
  ambientBurstStartedAt = performance.now();
  ambientLastFrameAt = ambientBurstStartedAt;
  ambientBurstDuration = ambientRandom(6500, 8000);
  ambientLastBurstAt = Date.now();
  if (isInitial) ambientInitialDone = true;
  elements.weatherEffects.style.opacity = '1';
  ambientRaf = window.requestAnimationFrame(drawAmbientFrame);
  return true;
}

function drawAmbientFrame(now) {
  if (!ambientBurstActive) return;
  const canvas = elements.weatherEffects;
  const ctx = canvas?.getContext('2d');
  if (!ctx) {
    stopAmbientBurst(false);
    return;
  }
  const elapsed = now - ambientBurstStartedAt;
  if (elapsed >= ambientBurstDuration) {
    stopAmbientBurst(true);
    return;
  }
  const dt = Math.min(0.05, Math.max(0, (now - ambientLastFrameAt) / 1000));
  ambientLastFrameAt = now;
  const envelope = Math.max(0, Math.min(
    1, elapsed / 900, (ambientBurstDuration - elapsed) / 1400
  ));
  const w = ambientCanvasWidth;
  const h = ambientCanvasHeight;
  const theme = document.documentElement.dataset.theme;
  ctx.clearRect(0, 0, w, h);

  if (ambientBurstType === 'nieve') {
    const windy = (isFiniteNumber(ambientCurrent?.wind_gusts_10m) &&
        ambientCurrent.wind_gusts_10m >= 40) ||
      (isFiniteNumber(ambientCurrent?.wind_speed_10m) &&
        ambientCurrent.wind_speed_10m >= 28);
    const drift = windy ? 30 : 7;
    ctx.fillStyle = theme === 'light'
      ? `rgba(105, 155, 195, ${0.72 * envelope})`
      : `rgba(255, 255, 255, ${0.82 * envelope})`;
    for (const p of ambientParticles) {
      p.x += (drift + Math.sin(now / 720 + p.phase) * p.sway) * dt;
      p.y += p.vy * dt;
      if (p.y > h + 6) { p.y = -6; p.x = ambientRandom(0, w); }
      if (p.x > w + 8) p.x = -8;
      ctx.beginPath();
      ctx.arc(p.x, p.y, p.r, 0, Math.PI * 2);
      ctx.fill();
    }
  } else if (ambientBurstType === 'gotas') {
    ctx.strokeStyle = `rgba(70, 145, 220, ${0.38 * envelope})`;
    ctx.lineWidth = 1.6;
    ctx.lineCap = 'round';
    ctx.beginPath();
    for (const p of ambientParticles) {
      p.x -= 72 * dt;
      p.y += p.vy * dt;
      if (p.y > h + 22) { p.y = ambientRandom(-90, -18); p.x = ambientRandom(0, w + 80); }
      ctx.moveTo(p.x, p.y);
      ctx.lineTo(p.x - p.len * 0.16, p.y + p.len);
    }
    ctx.stroke();
  } else if (ambientBurstType === 'nubes' || ambientBurstType === 'niebla') {
    const fog = ambientBurstType === 'niebla';
    for (const p of ambientParticles) {
      p.x += p.vx * dt;
      if (fog) {
        if (p.x - p.rx > w) p.x = -p.rx;
        ctx.fillStyle = theme === 'dark'
          ? `rgba(190, 210, 230, ${p.alpha * envelope})`
          : `rgba(235, 244, 250, ${p.alpha * 1.35 * envelope})`;
        ctx.beginPath();
        ctx.ellipse(p.x, p.y, p.rx, p.ry, 0, 0, Math.PI * 2);
        ctx.fill();
      } else {
        if (p.x > w + 190) p.x = -190;
        ctx.fillStyle = theme === 'dark'
          ? `rgba(190, 210, 230, ${p.alpha * envelope})`
          : `rgba(255, 255, 255, ${p.alpha * 1.25 * envelope})`;
        const s = p.scale;
        ctx.beginPath();
        ctx.ellipse(p.x, p.y, 58 * s, 20 * s, 0, 0, Math.PI * 2);
        ctx.ellipse(p.x - 34 * s, p.y + 5 * s, 38 * s, 15 * s, 0, 0, Math.PI * 2);
        ctx.ellipse(p.x + 36 * s, p.y + 5 * s, 42 * s, 16 * s, 0, 0, Math.PI * 2);
        ctx.fill();
      }
    }
  } else if (ambientBurstType === 'viento') {
    ctx.strokeStyle = theme === 'light'
      ? `rgba(70, 120, 165, ${0.34 * envelope})`
      : `rgba(220, 240, 255, ${0.38 * envelope})`;
    ctx.lineWidth = 2;
    ctx.lineCap = 'round';
    for (const p of ambientParticles) {
      p.x += p.vx * dt;
      if (p.x - p.len > w) {
        p.x = ambientRandom(-260, -90);
        p.y = ambientRandom(h * 0.08, h * 0.88);
      }
      const wave = Math.sin(now / 260 + p.phase) * p.amp;
      ctx.beginPath();
      ctx.moveTo(p.x, p.y);
      ctx.quadraticCurveTo(p.x + p.len * 0.52, p.y - wave, p.x + p.len, p.y + wave * 0.35);
      ctx.stroke();
    }
  } else if (ambientBurstType === 'calor') {
    const gradient = ctx.createRadialGradient(
      w / 2, -h * 0.28, 0, w / 2, -h * 0.28, Math.max(w, h) * 0.82
    );
    gradient.addColorStop(0, `rgba(255, 190, 70, ${0.2 * envelope})`);
    gradient.addColorStop(0.55, `rgba(255, 150, 55, ${0.08 * envelope})`);
    gradient.addColorStop(1, 'rgba(255, 140, 50, 0)');
    ctx.fillStyle = gradient;
    ctx.fillRect(0, 0, w, h);
    ctx.lineWidth = 2;
    for (const p of ambientParticles) {
      const progress = (elapsed / 1000 * p.speed + p.offset) % 1;
      const y = progress * h * 0.58;
      ctx.strokeStyle = `rgba(255, 165, 65, ${(1 - progress) * 0.16 * envelope})`;
      ctx.beginPath();
      for (let x = -20; x <= w + 20; x += 34) {
        const waveY = y + Math.sin(x / 58 + now / 420 + p.offset * 9) * 6;
        if (x === -20) ctx.moveTo(x, waveY);
        else ctx.lineTo(x, waveY);
      }
      ctx.stroke();
    }
  }

  ambientRaf = window.requestAnimationFrame(drawAmbientFrame);
}

window.addEventListener('scroll', () => {
  if (isTerminalTheme()) return;
  const now = performance.now();
  const elapsed = now - ambientScrollAnchorAt;
  if (elapsed < 120) return;
  const distance = Math.abs(window.scrollY - ambientScrollAnchorY);
  const velocity = distance / (elapsed / 1000);
  ambientScrollAnchorY = window.scrollY;
  ambientScrollAnchorAt = now;
  if (isSunCardVisible() && !ambientInitialDone && ambientEffectForCurrent(ambientCurrent)) {
    scheduleAmbientInitial(300);
  }
  if (velocity >= 1400 && distance >= 160 && !ambientBurstActive &&
      Date.now() - ambientLastBurstAt >= 45000 && isSunCardVisible()) {
    startAmbientBurst(false);
  }
}, { passive: true });

window.addEventListener('resize', () => {
  if (ambientBurstActive) resizeAmbientCanvas();
});

document.addEventListener('visibilitychange', () => {
  if (document.hidden || isTerminalTheme()) {
    clearAmbientTimers();
    if (ambientBurstActive) stopAmbientBurst(false);
  } else if (!ambientInitialDone) {
    const type = AMBIENT_FORCED_EFFECT || ambientEffectForCurrent(ambientCurrent);
    if (type) scheduleAmbientInitial(900);
  } else {
    scheduleAmbientRepeat();
  }
});

ambientReducedMotion.addEventListener?.('change', () => {
  if (ambientReducedMotion.matches) {
    clearAmbientTimers();
    if (ambientBurstActive) stopAmbientBurst(false);
  } else {
    updateAmbientEffect(ambientCurrent);
  }
});

if (AMBIENT_FORCED_EFFECT) scheduleAmbientInitial(700);

function currentSummary(current) {
  // Bloque «En palabras simples»: sin tecnicismos (regla dura).
  const rain = isFiniteNumber(current.precipitation) ? current.precipitation : 0;
  const wind = isFiniteNumber(current.wind_speed_10m) ? current.wind_speed_10m : null;
  const parts = [];
  parts.push(rain > 0
    ? 'Está lloviendo en Tempoal en este momento.'
    : 'No está lloviendo en este momento.');
  if (wind !== null) {
    const fuerza = wind >= 40 ? 'muy fuerte'
      : wind >= 25 ? 'fuerte'
      : wind >= 12 ? 'moderado' : 'tranquilo';
    parts.push(`El viento está ${fuerza}, soplando desde el ${cardinalDirection(current.wind_direction_10m)}` +
      (wind >= 25 ? '; aseguren cosas sueltas.' : '.'));
  }
  return parts.join(' ');
}

function validInterpretation() {
  if (!interpretation?.text || !isFiniteNumber(interpretation.generatedAt)) return null;
  const age = Date.now() - interpretation.generatedAt;
  if (age < -15 * 60 * 1000 || age > INTERPRETATION_MAX_AGE_MS) return null;
  // Un texto generado hoy con datos de ayer no es de hoy.
  const weatherDate = typeof interpretation.weatherTime === 'string'
    ? interpretation.weatherTime.slice(0, 10) : '';
  if (weatherDate && weatherDate !== tempoalTodayDateString()) return null;
  return interpretation;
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
    elements.summarySource.textContent = `Actualizado a las ${time} · ClimaTempoal, proyecto comunitario no oficial`;
  } else {
    elements.summarySource.textContent = 'Resumen hecho en la página con los datos de Open-Meteo';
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
  elements.currentDataTime.textContent = current.time
    ? `Dato de las ${timeFromIso(current.time)} · se renueva cada 10 minutos`
    : 'Se renueva cada 10 minutos';
  updateTerminalStatusData(current.time);
  const photoSummary = currentPhotoSummary(data);
  elements.currentPhoto.src = photoForSummary(photoSummary, current.is_day === 0);
  elements.currentPhoto.alt = `Foto de ${labelFromSummary(photoSummary).toLowerCase()} según el clima actual en Tempoal`;
  applyTemperatureStyle(elements.currentTemp, current.temperature_2m);
  elements.currentTemp.textContent = isFiniteNumber(current.temperature_2m)
    ? formatNumber(Math.round(current.temperature_2m))
    : '—';
  elements.currentCondition.textContent = labelFromSummary(photoSummary);
  elements.currentFeels.textContent = isFiniteNumber(current.apparent_temperature)
    ? `Sensación térmica: ${formatTemp(current.apparent_temperature)}`
    : 'Sensación térmica: —';
  localSummaryText = currentSummary(current);
  updateSummary();

  updateSunArc(today.sunrise?.[0] || null, today.sunset?.[0] || null, today.sunrise?.[1] || null, today.time?.[0] || null);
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

  updateAmbientEffect(current);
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
    return `<rect class="rain-bar" fill="${rainColor(probability, '#8ec9e8')}" x="${xFor(index) - barWidth / 2}" y="${baseline - barHeight}" width="${barWidth}" height="${barHeight}" rx="4"><title>${timeFromIso(hour.time)}: ${formatNumber(probability)}% de probabilidad de lluvia</title></rect>`;
  }).join('');

  const points = hours
    .map((hour, index) => isFiniteNumber(hour.temperature) ? [xFor(index), yFor(hour.temperature), hour] : null)
    .filter(Boolean);
  const linePath = points.map(([x, y], index) => `${index === 0 ? 'M' : 'L'}${x.toFixed(1)},${y.toFixed(1)}`).join(' ');
  const areaPath = points.length
    ? `${linePath} L${points[points.length - 1][0].toFixed(1)},${baseline} L${points[0][0].toFixed(1)},${baseline} Z`
    : '';
  const circles = points.map(([x, y, hour]) =>
    `<circle class="temp-point" cx="${x}" cy="${y}" r="4" fill="${temperatureColor(hour.temperature)}"><title>${timeFromIso(hour.time)}: ${formatTemp(hour.temperature)}</title></circle>`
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
    applyTemperatureStyle(temp, hour.temperature, true);
    const rain = document.createElement('span');
    rain.textContent = isFiniteNumber(hour.rainProbability)
      ? `Lluvia ${formatNumber(Math.round(hour.rainProbability))}%`
      : 'Lluvia —';
    rain.style.color = rainColor(hour.rainProbability, 'currentColor');
    chip.append(time, temp, rain);
    elements.hourlySummary.append(chip);
  });
}

function dayLabel(dateString, index) {
  if (typeof dateString === 'string' && dateString === tempoalTodayDateString()) return 'Hoy';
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
  return row;
}

function specialDayEvents(daily, index) {
  const code = daily.weather_code?.[index];
  const tempMax = daily.temperature_2m_max?.[index];
  const tempMin = daily.temperature_2m_min?.[index];
  const previousMax = index > 0 ? daily.temperature_2m_max?.[index - 1] : null;
  const previousMin = index > 0 ? daily.temperature_2m_min?.[index - 1] : null;
  const rainProbability = daily.precipitation_probability_max?.[index];
  const rainSum = daily.precipitation_sum?.[index];
  const gustMax = daily.wind_gusts_10m_max?.[index];
  const sector = windSector(daily.wind_direction_10m_dominant?.[index]);
  const fromNorth = ['NORTE', 'NORESTE', 'NOROESTE'].includes(sector);
  const markedDrop =
    (isFiniteNumber(previousMax) && isFiniteNumber(tempMax) && previousMax - tempMax >= 4) ||
    (isFiniteNumber(previousMin) && isFiniteNumber(tempMin) && previousMin - tempMin >= 3);
  const events = [];

  if ([95, 96, 99].includes(code)) {
    events.push({ label: 'Tormenta', className: 'event-storm', color: '#b388ff', priority: 100 });
  }
  if (fromNorth && isFiniteNumber(gustMax) && gustMax >= 30 && markedDrop) {
    events.push({ label: 'Descenso con norte', className: 'event-cold-front', color: '#4ea8de', priority: 95 });
  } else if (fromNorth && isFiniteNumber(gustMax) && gustMax >= 30) {
    events.push({
      label: gustMax >= 50 ? 'Norte fuerte' : 'Norte',
      className: 'event-north',
      color: '#56ccac',
      priority: 85
    });
  }
  if ((isFiniteNumber(rainSum) && rainSum >= 10) ||
      (isFiniteNumber(rainProbability) && rainProbability >= 80 &&
       isFiniteNumber(rainSum) && rainSum >= 5)) {
    events.push({ label: 'Lluvia fuerte', className: 'event-heavy-rain', color: '#eb5757', priority: 80 });
  }
  if (isFiniteNumber(gustMax) && gustMax >= 40 &&
      !events.some((event) => event.className === 'event-north' || event.className === 'event-cold-front')) {
    events.push({ label: 'Viento fuerte', className: 'event-wind', color: '#f2c94c', priority: 75 });
  }
  if (isFiniteNumber(tempMax) && tempMax >= 35) {
    events.push({ label: 'Calor fuerte', className: 'event-heat', color: '#f2994a', priority: 70 });
  }
  if ([45, 48].includes(code)) {
    events.push({ label: 'Niebla', className: 'event-fog', color: '#9fb3c8', priority: 60 });
  }

  return events.sort((a, b) => b.priority - a.priority).slice(0, 2);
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
    const events = specialDayEvents(daily, index);
    if (events.length) {
      card.classList.add('has-event', events[0].className);
      card.style.setProperty('--event-color', events[0].color);
    }

    const expandId = `day-details-${index}`;
    const toggle = document.createElement('button');
    toggle.className = 'day-toggle';
    toggle.type = 'button';
    toggle.setAttribute('aria-expanded', 'false');
    toggle.setAttribute('aria-controls', expandId);
    toggle.setAttribute('aria-label', `Ver detalles de ${dayLabel(date, index)} ${shortDateLabel(date)}`);

    const summaryMain = document.createElement('span');
    summaryMain.className = 'day-summary-main';
    const name = document.createElement('span');
    name.className = 'day-name';
    name.textContent = dayLabel(date, index);
    const dateLabel = document.createElement('span');
    dateLabel.className = 'day-date';
    dateLabel.textContent = shortDateLabel(date);
    summaryMain.append(name, dateLabel);

    if (events.length) {
      const badges = document.createElement('span');
      badges.className = 'day-event-badges';
      events.forEach((event) => {
        const badge = document.createElement('span');
        badge.className = `day-event-badge ${event.className}`;
        badge.style.setProperty('--badge-color', event.color);
        badge.textContent = event.label;
        badges.append(badge);
      });
      summaryMain.append(badges);
    }

    const summaryWeather = document.createElement('span');
    summaryWeather.className = 'day-summary-weather';
    const icon = document.createElement('span');
    icon.className = 'day-icon';
    icon.innerHTML = weatherIconSvg(daily.weather_code?.[index], 1);

    const temps = document.createElement('span');
    temps.className = 'day-temps';
    const max = document.createElement('strong');
    max.textContent = formatTemp(daily.temperature_2m_max?.[index]);
    applyTemperatureStyle(max, daily.temperature_2m_max?.[index], true);
    const min = document.createElement('span');
    min.className = 'day-temp-min';
    min.textContent = `/ ${formatTemp(daily.temperature_2m_min?.[index])}`;
    applyTemperatureStyle(min, daily.temperature_2m_min?.[index], true);
    temps.append(max, min);

    const rainProbability = daily.precipitation_probability_max?.[index];
    const rainBrief = document.createElement('span');
    rainBrief.className = 'day-rain-brief';
    rainBrief.textContent = isFiniteNumber(rainProbability)
      ? `Lluvia ${formatNumber(Math.round(rainProbability))}%`
      : 'Lluvia —';
    rainBrief.style.color = rainColor(rainProbability, 'currentColor');
    summaryWeather.append(icon, temps, rainBrief);

    const chevron = document.createElement('span');
    chevron.className = 'day-chevron';
    chevron.setAttribute('aria-hidden', 'true');
    chevron.innerHTML = '<svg viewBox="0 0 24 24"><path d="m6 9 6 6 6-6"></path></svg>';

    toggle.append(summaryMain, summaryWeather, chevron);

    const expand = document.createElement('div');
    expand.className = 'day-expand';
    expand.id = expandId;
    expand.hidden = true;

    const condition = document.createElement('p');
    condition.className = 'day-condition';
    condition.textContent = conditionForCode(daily.weather_code?.[index], 1);

    const details = document.createElement('dl');
    details.className = 'day-details';
    const rainSum = daily.precipitation_sum?.[index];
    const rainRow = addDetail(details, 'Lluvia', isFiniteNumber(rainProbability)
      ? `${formatNumber(Math.round(rainProbability))}%`
      : '—');
    rainRow.querySelector('dd').style.color = rainColor(rainProbability, 'currentColor');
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
    addDetail(details, 'Amanecer', timeFromIso(daily.sunrise?.[index]));
    addDetail(details, 'Atardecer', timeFromIso(daily.sunset?.[index]));

    expand.append(condition, details);
    toggle.addEventListener('click', () => {
      const willExpand = toggle.getAttribute('aria-expanded') !== 'true';
      toggle.setAttribute('aria-expanded', String(willExpand));
      toggle.setAttribute(
        'aria-label',
        `${willExpand ? 'Ocultar' : 'Ver'} detalles de ${dayLabel(date, index)} ${shortDateLabel(date)}`
      );
      expand.hidden = !willExpand;
      card.classList.toggle('is-expanded', willExpand);
    });

    card.append(toggle, expand);
    elements.dailyGrid.append(card);
  });
}

function renderWeather(data, ensemble = latestEnsembleData) {
  latestEnsembleData = ensemble || null;
  renderCurrent(data);
  renderTodayBlocks(data);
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
      'wind_speed_10m', 'wind_direction_10m', 'wind_gusts_10m',
      'surface_pressure', 'cloud_cover'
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

function ensembleApiUrl() {
  const params = new URLSearchParams({
    latitude: '21.5189',
    longitude: '-98.3867',
    timezone: TIME_ZONE,
    forecast_days: '1',
    models: 'ecmwf_ifs025_ensemble',
    hourly: 'temperature_2m,precipitation'
  });
  return `https://ensemble-api.open-meteo.com/v1/ensemble?${params.toString()}`;
}

async function fetchEnsemble() {
  try {
    const ensemble = await fetchJsonWithTimeout(ensembleApiUrl(), {
      headers: { Accept: 'application/json' }
    });
    const hourly = ensemble?.hourly || {};
    const hasMembers = Object.keys(hourly)
      .some((key) => key.startsWith('temperature_2m_member'));
    return Array.isArray(hourly.time) && hourly.time.length && hasMembers
      ? ensemble
      : null;
  } catch (_) {
    // El ensemble mejora la probabilidad, pero no debe tumbar la web:
    // sin él se conserva el pronóstico determinista como respaldo.
    return null;
  }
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
  const cacheEsFuturo = cacheAge < -5 * 60 * 1000;
  if (weatherCache && !cacheEsFuturo && cacheAge < CACHE_TTL_MS && isFreshWeatherData(weatherCache.data)) {
    renderWeather(weatherCache.data, weatherCache.ensemble || null);
    setStatus('ok', 'Datos del clima listos.', weatherCache);
    showNotice('');
    return;
  }

  isFetchingWeather = true;
  setStatus('', weatherCache
    ? 'Actualizando datos automáticamente…'
    : 'Cargando datos del clima · actualización automática cada 10 minutos', weatherCache);

  try {
    const [data, ensemble] = await Promise.all([
      fetchJsonWithTimeout(weatherApiUrl(), {
        headers: { Accept: 'application/json' }
      }),
      fetchEnsemble()
    ]);
    if (!data?.current || !data?.hourly || !data?.daily) {
      throw new Error('Respuesta incompleta de Open-Meteo');
    }
    if (!isFreshWeatherData(data)) {
      throw new Error(`Datos desactualizados de Open-Meteo (${weatherDataDateString(data) || 'sin fecha'})`);
    }
    const cache = { fetchedAt: Date.now(), data, ensemble };
    saveWeatherCache(cache);
    renderWeather(data, ensemble);
    setStatus('ok', 'Datos del clima actualizados.', cache);
    showNotice('');
  } catch (error) {
    if (weatherCache?.data && isFreshWeatherData(weatherCache.data)) {
      renderWeather(weatherCache.data, weatherCache.ensemble || null);
      setStatus('error', 'No se pudo actualizar automáticamente en este momento.', weatherCache);
      showNotice(
        `No pudimos consultar Open-Meteo ahora. Se muestra el último dato guardado de hoy, consultado el ${formatQueryTime(weatherCache.fetchedAt)}. La web volverá a intentarlo automáticamente.`
      );
    } else {
      const staleDate = weatherCache?.data ? weatherDataDateString(weatherCache.data) : '';
      setStatus('error', 'Datos desactualizados · reintento automático en unos minutos.', null);
      showNotice(
        staleDate
          ? `Los datos guardados son del ${staleDate} y ya no corresponden a hoy, así que no se muestran como actuales. La web volverá a consultar Open-Meteo automáticamente.`
          : 'No pudimos consultar Open-Meteo y todavía no hay datos de hoy guardados en este navegador. La web volverá a intentarlo automáticamente.'
      );
      elements.currentCondition.textContent = 'Datos desactualizados';
      localSummaryText = 'La página seguirá disponible y volverá a consultar el clima automáticamente.';
      updateSummary();
      elements.todayBlocks.innerHTML = '<p class="empty-state card">Los datos guardados son de otro día. Estamos actualizando el pronóstico de hoy.</p>';
      elements.hourlyChart.innerHTML = '<p class="empty-state">Los datos guardados son de otro día. Estamos actualizando la gráfica de hoy.</p>';
      elements.dailyGrid.innerHTML = '<p class="empty-state card">Los datos guardados son de otro día. Estamos actualizando el pronóstico de la semana.</p>';
      updateSunArc(latestSunrise, latestSunset, latestNextSunrise, staleDate || null);
      updateAmbientEffect(null);
      latestWeatherData = null;
      elements.whatsappCardButton.disabled = true;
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


function setCanvasFont(ctx, size, weight = 800) {
  ctx.font = `${weight} ${size}px system-ui, -apple-system, "Segoe UI", sans-serif`;
}

function fitCanvasFont(ctx, text, maxWidth, startSize, minSize, weight = 800) {
  let size = startSize;
  setCanvasFont(ctx, size, weight);
  while (size > minSize && ctx.measureText(text).width > maxWidth) {
    size -= 1;
    setCanvasFont(ctx, size, weight);
  }
  return size;
}

function drawCanvasTextFit(ctx, text, x, y, maxWidth, options = {}) {
  const {
    size = 24,
    minSize = 13,
    weight = 800,
    color = '#ffffff',
    align = 'left',
    stroke = false
  } = options;
  fitCanvasFont(ctx, text, maxWidth, size, minSize, weight);
  ctx.save();
  ctx.fillStyle = color;
  ctx.textAlign = align;
  ctx.textBaseline = 'alphabetic';
  if (stroke) {
    ctx.lineWidth = 5;
    ctx.strokeStyle = 'rgba(8, 16, 30, 0.88)';
    ctx.lineJoin = 'round';
    ctx.strokeText(text, x, y);
  }
  ctx.fillText(text, x, y);
  const width = ctx.measureText(text).width;
  ctx.restore();
  return width;
}

function telegramDateLabel(dateString) {
  const match = typeof dateString === 'string'
    ? dateString.match(/^(\d{4})-(\d{2})-(\d{2})/)
    : null;
  if (!match) return 'TEMPOAL';
  const [, year, month, day] = match;
  const date = new Date(Date.UTC(Number(year), Number(month) - 1, Number(day)));
  const weekday = new Intl.DateTimeFormat('es-419', {
    timeZone: 'UTC', weekday: 'long'
  }).format(date).toUpperCase();
  const monthName = new Intl.DateTimeFormat('es-419', {
    timeZone: 'UTC', month: 'long'
  }).format(date).toUpperCase();
  return `${weekday} ${Number(day)} ${monthName} ${year}`;
}

function confidenceForBlocks(summaries) {
  const ensembleSummaries = summaries.filter((summary) =>
    summary?.usesEnsemble &&
    isFiniteNumber(summary.tempSpread) &&
    isFiniteNumber(summary.rainProbabilityEnsemble)
  );
  if (summaries.length && ensembleSummaries.length === summaries.length) {
    const meanSpread = average(
      ensembleSummaries.map((summary) => summary.tempSpread)
    );
    const minimumRainAgreement = Math.min(...ensembleSummaries.map((summary) =>
      Math.max(
        summary.rainProbabilityEnsemble,
        100 - summary.rainProbabilityEnsemble
      )
    ));
    if (meanSpread <= 1.5 && minimumRainAgreement >= 80) {
      return { label: 'ALTA', segments: 4, color: '#2ecc71' };
    }
    if (meanSpread >= 3.0 || minimumRainAgreement < 60) {
      return { label: 'BAJA', segments: 2, color: '#f2994a' };
    }
    return { label: 'MEDIA', segments: 3, color: '#f2c94c' };
  }

  const probs = summaries.map((summary) => summary?.rainProbability || 0);
  const spread = probs.length ? Math.max(...probs) - Math.min(...probs) : 0;
  const directions = new Set(
    summaries.map((summary) => summary?.windDirection).filter(Boolean)
  );
  if (spread >= 60 || directions.size >= 3) {
    return { label: 'BAJA', segments: 2, color: '#f2994a' };
  }
  if (spread <= 30 && directions.size <= 1) {
    return { label: 'ALTA', segments: 4, color: '#2ecc71' };
  }
  return { label: 'MEDIA', segments: 3, color: '#f2c94c' };
}

function glyphForCode(code) {
  if (code === 0 || code === 1) return '☀';
  if ([45, 48, 2, 3].includes(code)) return '☁';
  if ([51, 53, 55, 61].includes(code)) return '☂';
  if ([71, 73, 75, 77, 85, 86].includes(code)) return '❄';
  return '☔';
}

function drawCanvasMoon(ctx, x, y) {
  ctx.save();
  ctx.fillStyle = '#e2e8f0';
  ctx.beginPath();
  ctx.arc(x + 11, y + 11, 11, 0, Math.PI * 2);
  ctx.fill();
  ctx.fillStyle = '#16273f';
  ctx.beginPath();
  ctx.arc(x + 19, y + 7, 11, 0, Math.PI * 2);
  ctx.fill();
  ctx.restore();
}

function drawRainIcon(ctx, cx, y) {
  ctx.save();
  ctx.fillStyle = '#dce4f0';
  ctx.beginPath();
  ctx.moveTo(cx, y);
  ctx.quadraticCurveTo(cx - 11, y + 13, cx - 9, y + 19);
  ctx.arc(cx, y + 19, 9, Math.PI, 0, true);
  ctx.quadraticCurveTo(cx + 11, y + 13, cx, y);
  ctx.fill();
  ctx.restore();
}

function drawWindIcon(ctx, cx, y) {
  ctx.save();
  ctx.strokeStyle = '#dce4f0';
  ctx.lineWidth = 2.4;
  ctx.lineCap = 'round';
  [24, 16, 20].forEach((length, index) => {
    const yy = y + 4 + index * 8;
    ctx.beginPath();
    ctx.moveTo(cx - 12, yy);
    ctx.lineTo(cx - 12 + length, yy);
    if (index === 0) ctx.arc(cx + 12, yy - 1, 5, Math.PI * 0.55, Math.PI * 1.65);
    ctx.stroke();
  });
  ctx.restore();
}

function drawGaugeIcon(ctx, cx, y) {
  ctx.save();
  ctx.strokeStyle = '#dce4f0';
  ctx.lineWidth = 2.4;
  ctx.lineCap = 'round';
  ctx.beginPath();
  ctx.arc(cx, y + 15, 12, Math.PI, 0);
  ctx.stroke();
  ctx.beginPath();
  ctx.moveTo(cx, y + 15);
  ctx.lineTo(cx - 6, y + 7);
  ctx.stroke();
  ctx.fillStyle = '#dce4f0';
  ctx.beginPath();
  ctx.arc(cx, y + 15, 2.6, 0, Math.PI * 2);
  ctx.fill();
  ctx.restore();
}

function drawTelegramPanel(ctx, definition, summary, photo, x) {
  const panelY = 158;
  const panelWidth = 372;
  const panelHeight = 470;

  ctx.save();
  roundedRect(ctx, x, panelY, panelWidth, panelHeight, 18);
  ctx.fillStyle = '#16273f';
  ctx.fill();
  ctx.strokeStyle = '#2a3f5f';
  ctx.lineWidth = 2;
  ctx.stroke();
  ctx.restore();

  const chipText = definition.hours.toUpperCase();
  setCanvasFont(ctx, 15, 850);
  const chipWidth = Math.ceil(ctx.measureText(chipText).width) + 20;
  if (definition.night && [0, 1].includes(summary?.code)) {
    drawCanvasMoon(ctx, x + 18, panelY + 14);
  } else {
    drawCanvasTextFit(ctx, glyphForCode(summary?.code), x + 18, panelY + 38, 34, {
      size: 30, minSize: 22, weight: 650, color: '#9fb3c8'
    });
  }
  drawCanvasTextFit(
    ctx, definition.name, x + 56, panelY + 38,
    panelWidth - 56 - chipWidth - 28,
    { size: 28, minSize: 20, weight: 900 }
  );
  ctx.save();
  roundedRect(ctx, x + panelWidth - 18 - chipWidth, panelY + 14, chipWidth, 26, 6);
  ctx.strokeStyle = '#2a3f5f';
  ctx.lineWidth = 1.5;
  ctx.stroke();
  ctx.restore();
  drawCanvasTextFit(
    ctx, chipText, x + panelWidth - 18 - chipWidth / 2, panelY + 32,
    chipWidth - 8,
    { size: 15, minSize: 12, weight: 850, color: '#9fb3c8', align: 'center' }
  );

  const photoX = x + 10;
  const photoY = panelY + 54;
  const photoWidth = panelWidth - 20;
  const photoHeight = 276;
  ctx.save();
  roundedRect(ctx, photoX, photoY, photoWidth, photoHeight, 12);
  ctx.fillStyle = '#16273f';
  ctx.fill();
  ctx.clip();
  if (photo) {
    const scale = Math.max(photoWidth / photo.naturalWidth, photoHeight / photo.naturalHeight);
    const drawWidth = photo.naturalWidth * scale;
    const drawHeight = photo.naturalHeight * scale;
    ctx.drawImage(
      photo,
      photoX + (photoWidth - drawWidth) / 2,
      photoY + (photoHeight - drawHeight) / 2,
      drawWidth,
      drawHeight
    );
  }
  const topShade = ctx.createLinearGradient(0, photoY, 0, photoY + photoHeight * 0.4);
  topShade.addColorStop(0, 'rgba(0, 0, 0, 0.43)');
  topShade.addColorStop(1, 'rgba(0, 0, 0, 0)');
  ctx.fillStyle = topShade;
  ctx.fillRect(photoX, photoY, photoWidth, photoHeight * 0.4);
  const bottomShade = ctx.createLinearGradient(
    0, photoY + photoHeight * 0.55, 0, photoY + photoHeight
  );
  bottomShade.addColorStop(0, 'rgba(0, 0, 0, 0)');
  bottomShade.addColorStop(1, 'rgba(0, 0, 0, 0.73)');
  ctx.fillStyle = bottomShade;
  ctx.fillRect(photoX, photoY + photoHeight * 0.55, photoWidth, photoHeight * 0.45);
  ctx.restore();

  if (!summary) {
    drawCanvasTextFit(ctx, 'SIN DATOS', photoX + photoWidth / 2, photoY + 145, photoWidth - 32, {
      size: 30, minSize: 20, weight: 900, align: 'center', stroke: true
    });
  } else {
    const tempText = isFiniteNumber(summary.tempMean)
      ? `${formatNumber(Math.round(summary.tempMean))}°`
      : '--°';
    const tempWidth = drawCanvasTextFit(ctx, tempText, photoX + 16, photoY + 104, 205, {
      size: 104, minSize: 72, weight: 950,
      color: temperatureColor(summary.tempMean), stroke: true
    });
    const feelsX = Math.min(photoX + 34 + tempWidth, photoX + photoWidth - 104);
    drawCanvasTextFit(ctx, 'SENSACIÓN', feelsX, photoY + 38, 96, {
      size: 13, minSize: 11, weight: 900, stroke: true
    });
    drawCanvasTextFit(ctx, 'TÉRMICA', feelsX, photoY + 56, 96, {
      size: 13, minSize: 11, weight: 900, stroke: true
    });
    const feelsText = isFiniteNumber(summary.feelsMean)
      ? `${formatNumber(Math.round(summary.feelsMean))}°`
      : '--°';
    drawCanvasTextFit(ctx, feelsText, feelsX, photoY + 102, 96, {
      size: 46, minSize: 32, weight: 950,
      color: temperatureColor(summary.feelsMean), stroke: true
    });
  }

  const stripY = photoY + photoHeight - 38;
  ctx.save();
  ctx.beginPath();
  roundedRect(ctx, photoX, photoY, photoWidth, photoHeight, 12);
  ctx.clip();
  ctx.fillStyle = 'rgba(0, 0, 0, 0.65)';
  ctx.fillRect(photoX, stripY, photoWidth, 38);
  ctx.fillStyle = '#d6263d';
  ctx.fillRect(photoX, stripY, 5, 38);
  ctx.restore();
  drawCanvasTextFit(
    ctx, summary ? labelFromSummary(summary) : 'SIN DATOS',
    photoX + 16, stripY + 27, photoWidth - 32,
    { size: 20, minSize: 13, weight: 900 }
  );

  const cellY = photoY + photoHeight + 8;
  const cellHeight = 114;
  const cellWidth = Math.floor((photoWidth - 16) / 3);
  const rainText = isFiniteNumber(summary?.rainProbability)
    ? `${formatNumber(Math.round(summary.rainProbability))}%`
    : '--';
  let direction = summary?.windDirection || '--';
  setCanvasFont(ctx, 16, 850);
  if (ctx.measureText(direction).width > cellWidth - 12) {
    direction = shortWindDirection(direction);
  }
  let windRange = '';
  if (isFiniteNumber(summary?.windMin) && isFiniteNumber(summary?.windMax) &&
      Math.round(summary.windMin) !== Math.round(summary.windMax)) {
    windRange = `${formatNumber(Math.round(summary.windMin))}–${formatNumber(Math.round(summary.windMax))} km/h`;
  } else if (isFiniteNumber(summary?.windMax)) {
    windRange = `${formatNumber(Math.round(summary.windMax))} km/h`;
  }
  const pressureText = isFiniteNumber(summary?.pressure)
    ? formatNumber(Math.round(summary.pressure))
    : '--';
  const cells = [
    {
      icon: drawRainIcon,
      lines: [
        [rainText, 28, 20, 900, rainColor(summary?.rainProbability), 72],
        ['PROB. LLUVIA', 13, 10, 650, '#9fb3c8', 100]
      ]
    },
    {
      icon: drawWindIcon,
      lines: [
        [direction, 16, 12, 850, '#ffffff', 62],
        [windRange, 20, 13, 850, '#ffffff', 90]
      ]
    },
    {
      icon: drawGaugeIcon,
      lines: [
        [pressureText, 28, 20, 900, '#ffffff', 72],
        ['MB', 13, 10, 650, '#9fb3c8', 100]
      ]
    }
  ];

  cells.forEach((cell, index) => {
    const cellX = photoX + index * (cellWidth + 8);
    const centerX = cellX + cellWidth / 2;
    ctx.save();
    roundedRect(ctx, cellX, cellY, cellWidth, cellHeight, 10);
    ctx.fillStyle = '#0f1c30';
    ctx.fill();
    ctx.strokeStyle = '#2a3f5f';
    ctx.lineWidth = 1.5;
    ctx.stroke();
    ctx.restore();
    cell.icon(ctx, centerX, cellY + 10);
    cell.lines.forEach(([text, size, minSize, weight, color, offsetY]) => {
      if (!text) return;
      drawCanvasTextFit(ctx, text, centerX, cellY + offsetY, cellWidth - 12, {
        size, minSize, weight, color, align: 'center'
      });
    });
  });
}

async function generateWhatsAppCard() {
  if (!latestWeatherData?.current) {
    showNotice('Todavía no hay datos del clima para generar la tarjeta. La web los consultará automáticamente.');
    return;
  }

  elements.whatsappCardButton.disabled = true;
  elements.whatsappCardButton.classList.add('is-busy');
  elements.whatsappCardButton.setAttribute('aria-busy', 'true');

  try {
    const data = latestWeatherData;
    const definitions = [
      { name: 'POR LA MAÑANA', hours: '06–12 h', start: 6, end: 12, night: false },
      { name: 'TARDE', hours: '12–18 h', start: 12, end: 18, night: false },
      { name: 'NOCHE', hours: '18–00 h', start: 18, end: 24, night: true }
    ];
    const summaries = definitions.map((definition) =>
      summarizeTodayBlock(data, definition.start, definition.end)
    );
    const [civilLogo, governmentLogo, ...photos] = await Promise.all([
      loadImage('assets/proteccion-civil.png'),
      loadImage('assets/gobierno-municipal.png'),
      ...summaries.map((summary, index) => summary
        ? loadImage(photoForSummary(summary, definitions[index].night))
        : Promise.resolve(null))
    ]);

    // La misma tarjeta diaria de Telegram: 1200×800 y tres paneles.
    const canvas = document.createElement('canvas');
    canvas.width = 1200;
    canvas.height = 800;
    const ctx = canvas.getContext('2d');
    if (!ctx) throw new Error('Canvas no disponible');

    ctx.fillStyle = '#0b1526';
    ctx.fillRect(0, 0, canvas.width, canvas.height);
    ctx.fillStyle = '#d6263d';
    ctx.fillRect(0, 0, canvas.width, 10);

    drawCanvasTextFit(ctx, telegramDateLabel(data.daily?.time?.[0]), 28, 72, 760, {
      size: 40, minSize: 28, weight: 900
    });
    drawCanvasTextFit(
      ctx, 'TEMPOAL, VERACRUZ  •  MONITOREO PROTECCIÓN CIVIL', 28, 112, 760,
      { size: 24, minSize: 17, weight: 650, color: '#9fb3c8' }
    );

    const logos = [civilLogo, governmentLogo].filter(Boolean);
    if (logos.length) {
      const logoBoxWidth = logos.length * 92 + (logos.length - 1) * 10 + 24;
      const logoBoxX = canvas.width - 28 - logoBoxWidth;
      ctx.save();
      roundedRect(ctx, logoBoxX, 20, logoBoxWidth, 112, 12);
      ctx.fillStyle = '#ffffff';
      ctx.fill();
      ctx.restore();
      logos.forEach((logo, index) => {
        drawImageContain(ctx, logo, logoBoxX + 12 + index * 102, 30, 92, 92);
      });
    }

    if (Number(String(data.daily?.time?.[0] || '').slice(5, 7)) === 12) {
      const colors = ['#d6263d', '#2ecc71', '#f2c94c'];
      [740, 810, 880].forEach((x, index) => {
        const length = 12 + (index % 3) * 7;
        ctx.save();
        ctx.strokeStyle = '#788291';
        ctx.lineWidth = 1.5;
        ctx.beginPath();
        ctx.moveTo(x, 10);
        ctx.lineTo(x, 10 + length);
        ctx.stroke();
        ctx.fillStyle = colors[index % colors.length];
        ctx.strokeStyle = '#ffffff';
        ctx.beginPath();
        ctx.arc(x, 18 + length, 8, 0, Math.PI * 2);
        ctx.fill();
        ctx.stroke();
        ctx.restore();
      });
    }

    ctx.save();
    ctx.strokeStyle = '#2a3f5f';
    ctx.lineWidth = 2;
    ctx.beginPath();
    ctx.moveTo(28, 138);
    ctx.lineTo(canvas.width - 28, 138);
    ctx.stroke();
    ctx.restore();

    definitions.forEach((definition, index) => {
      drawTelegramPanel(
        ctx, definition, summaries[index], photos[index], 24 + index * (372 + 18)
      );
    });

    const confidence = confidenceForBlocks(summaries);
    drawCanvasTextFit(ctx, 'NIVEL DE CONFIANZA DEL PRONÓSTICO', 28, 678, 500, {
      size: 22, minSize: 17, weight: 900, color: '#9fb3c8'
    });
    for (let index = 0; index < 4; index += 1) {
      ctx.save();
      roundedRect(ctx, 560 + index * 100, 656, 92, 18, 6);
      ctx.fillStyle = index < confidence.segments ? confidence.color : '#34445c';
      ctx.fill();
      ctx.restore();
    }
    setCanvasFont(ctx, 20, 900);
    const chipWidth = Math.ceil(ctx.measureText(confidence.label).width) + 28;
    const chipX = canvas.width - 28 - chipWidth;
    ctx.save();
    roundedRect(ctx, chipX, 654, chipWidth, 22, 8);
    ctx.fillStyle = confidence.color;
    ctx.fill();
    ctx.restore();
    drawCanvasTextFit(ctx, confidence.label, chipX + chipWidth / 2, 671, chipWidth - 12, {
      size: 20, minSize: 15, weight: 900,
      color: confidence.label === 'MEDIA' ? '#1a1a1a' : '#ffffff',
      align: 'center'
    });

    const generatedTime = new Intl.DateTimeFormat('es-419', {
      timeZone: TIME_ZONE, hour: '2-digit', minute: '2-digit', hourCycle: 'h23'
    }).format(new Date());
    const usesEnsemble = summaries.some((summary) => summary?.usesEnsemble);
    drawCanvasTextFit(
      ctx,
      usesEnsemble
        ? `Fuente: Open-Meteo  •  Ensemble ECMWF  •  Generado ${generatedTime} h  •  Protección Civil Tempoal`
        : `Fuente: Open-Meteo  •  Generado ${generatedTime} h  •  Protección Civil Tempoal`,
      canvas.width / 2, 760, canvas.width - 80,
      { size: 18, minSize: 14, weight: 650, color: '#9fb3c8', align: 'center' }
    );
    drawCanvasTextFit(
      ctx, 'nanarro.github.io/ClimaTempoal', canvas.width / 2, 788, 420,
      { size: 15, minSize: 12, weight: 750, color: '#9fb3c8', align: 'center' }
    );

    const blob = await new Promise((resolve) => canvas.toBlob(resolve, 'image/png'));
    if (!blob) throw new Error('No se pudo crear la imagen PNG');

    if (generatedShareCard?.url) URL.revokeObjectURL(generatedShareCard.url);
    const stamp = String(data.daily?.time?.[0] || '').replace(/[^0-9]/g, '') || 'hoy';
    const filename = `climatempoal-tarjeta-${stamp}.png`;
    const shareText = `La tarjeta de hoy en Tempoal. Consúltala también en ${SITE_URL}`;
    generatedShareCard = {
      blob,
      url: URL.createObjectURL(blob),
      filename,
      text: shareText
    };

    elements.sharePreview.src = generatedShareCard.url;
    elements.shareStatus.textContent = 'Así se verá la tarjeta de hoy. Pulsa Compartir para elegir WhatsApp u otra aplicación.';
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
    elements.whatsappCardButton.classList.remove('is-busy');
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
      title: 'La tarjeta de hoy en Tempoal',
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
  const current = document.documentElement.dataset.theme;
  const next = current === 'aero' || current === 'terminal'
    ? lastNormalTheme
    : (current === 'dark' ? 'light' : 'dark');
  setTheme(next, true);
});

elements.brandLogoWrap?.addEventListener('click', (event) => {
  event.preventDefault();
  const now = Date.now();
  brandLogoTapTimes = brandLogoTapTimes.filter((time) => now - time <= 3000);
  brandLogoTapTimes.push(now);
  if (brandLogoTapTimes.length >= 5) {
    brandLogoTapTimes = [];
    activateAeroTheme();
  }
});

elements.managerName?.addEventListener('click', () => {
  const now = Date.now();
  managerNameTapTimes = managerNameTapTimes.filter((time) => now - time <= 4000);
  managerNameTapTimes.push(now);
  if (managerNameTapTimes.length >= 7) {
    managerNameTapTimes = [];
    activateTerminalTheme();
  }
});

elements.whatsappCardButton.addEventListener('click', generateWhatsAppCard);
elements.shareButton.addEventListener('click', shareGeneratedCard);
elements.downloadShareButton.addEventListener('click', () => {
  downloadGeneratedCard();
  elements.whatsappFallbackLink.hidden = false;
  elements.shareStatus.textContent = 'Tarjeta PNG descargada. Si quieres, abre WhatsApp y adjunta la imagen.';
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
    loadAlert();
    if (Date.now() - lastInterpretationAttemptAt >= CACHE_TTL_MS) {
      loadInterpretation();
    }
  }
});

window.addEventListener('online', () => {
  refreshWeather();
  loadAlert();
  loadInterpretation();
});

window.setInterval(() => {
  if (document.visibilityState !== 'visible') return;
  updateSunArc();
  refreshWeather();
  loadAlert();
  if (Date.now() - lastInterpretationAttemptAt >= CACHE_TTL_MS) {
    loadInterpretation();
  }
}, 60 * 1000);

try {
  const savedTheme = localStorage.getItem(THEME_KEY);
  const savedBeforeSecret = localStorage.getItem(THEME_BEFORE_SECRET_KEY);
  if (savedTheme === 'light' || savedTheme === 'dark') {
    lastNormalTheme = savedTheme;
  } else if (savedBeforeSecret === 'light' || savedBeforeSecret === 'dark') {
    lastNormalTheme = savedBeforeSecret;
  } else {
    lastNormalTheme = window.matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light';
  }
} catch (_) {
  lastNormalTheme = 'light';
}
const requestedThemeInUrl = new URLSearchParams(window.location.search).get('tema');
const aeroRequestedInUrl = requestedThemeInUrl === 'aero';
const terminalRequestedInUrl = requestedThemeInUrl === 'terminal';
setTheme(
  document.documentElement.dataset.theme || 'light',
  aeroRequestedInUrl || terminalRequestedInUrl
);
if (terminalRequestedInUrl) {
  showThemeToast('MODO TERMINAL // ACCESO CONCEDIDO');
} else if (aeroRequestedInUrl) {
  showThemeToast('Tema oculto: Frutiger Aero');
}
if (weatherCache?.data) {
  renderWeather(weatherCache.data, weatherCache.ensemble || null);
  const age = Date.now() - weatherCache.fetchedAt;
  if (age < CACHE_TTL_MS) {
    setStatus('ok', 'Datos del clima listos.', weatherCache);
  } else {
    setStatus('', 'Mostrando el último dato guardado mientras se actualiza automáticamente.', weatherCache);
  }
}

async function loadAlert() {
  const banner = document.getElementById('alerta-banner');
  if (!banner) return;
  try {
    const data = await fetchJsonWithTimeout('data/alerta-actual.json', { cache: 'no-cache' });
    const eventos = (data && data.eventos) || [];
    const actualizada = data && data.actualizada ? new Date(data.actualizada) : null;
    const edadAlerta = actualizada ? Date.now() - actualizada.getTime() : Infinity;
    const vigente = actualizada && edadAlerta >= -15 * 60 * 1000 && edadAlerta < 6 * 60 * 60 * 1000;
    if (!eventos.length || !vigente) { banner.hidden = true; return; }
    const sev = Math.max(...eventos.map((e) => e.severidad || 1));
    const icono = sev >= 3 ? '🆘' : sev === 2 ? '🚨' : '⚠️';
    const hora = actualizada.toLocaleTimeString('es-MX', { timeZone: TIME_ZONE, hour: '2-digit', minute: '2-digit', hourCycle: 'h23' });
    const esc = (s) => String(s || '').replace(/[&<>"']/g,
      (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
    banner.innerHTML = '<h2>' + icono + ' Aviso importante para Tempoal</h2>'
      + eventos.map((e) =>
          '<p><strong>' + esc(e.titulo) + '.</strong> ' + esc(e.detalle) + '</p>'
          + '<p class="alerta-preparar">👉 ' + esc(e.preparar) + '</p>').join('')
      + '<p class="alerta-hora">Detectado automáticamente a las ' + hora + ' h · Datos de Open-Meteo</p>';
    banner.hidden = false;
  } catch (_) {
    banner.hidden = true;
  }
}

refreshWeather();
loadAlert();
loadInterpretation();
loadArchive();
