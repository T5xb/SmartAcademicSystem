/* ==========================================================
   Rushd - Schedule page: "Save image"
   Draws the current timetable onto a canvas and downloads it.
   Uses the state and helpers of script.js when it is clicked.
   ========================================================== */

// Sizes in px, before the image is scaled up.
const IMAGE = { width: 1000, pad: 24, headerH: 60, dayHeadH: 36, rowH: 64, timeW: 70, scale: 2 };
const IMAGE_FONT = 'Inter, "IBM Plex Sans Arabic", sans-serif';
const IMAGE_MONO = '"JetBrains Mono", monospace';
const IMAGE_COLORS = {
  light: { bg: '#F2F5F3', title: '#102019', muted: '#55655D', frame: '#FFFFFF', line: '#D3DCD6', day: '#1E2B24' },
  dark: { bg: '#0c0f10', title: '#ffffff', muted: '#8b949e', frame: '#111415', line: '#2a2e30', day: '#e2e8f0' },
};

/* ---------- Colours and canvas helpers ---------- */
function hexToRgba(hex, alpha) {
  const n = parseInt(hex.slice(1), 16);
  return `rgba(${(n >> 16) & 255}, ${(n >> 8) & 255}, ${n & 255}, ${alpha})`;
}

function mixWithWhite(hex, amount) {
  const n = parseInt(hex.slice(1), 16);
  const mix = (c) => Math.round(c + (255 - c) * amount);
  return `rgb(${mix((n >> 16) & 255)}, ${mix((n >> 8) & 255)}, ${mix(n & 255)})`;
}

function mixWithBlack(hex, amount) {
  const n = parseInt(hex.slice(1), 16);
  const mix = (c) => Math.round(c * (1 - amount));
  return `rgb(${mix((n >> 16) & 255)}, ${mix((n >> 8) & 255)}, ${mix(n & 255)})`;
}

function roundRect(ctx, x, y, w, h, r) {
  ctx.beginPath();
  ctx.moveTo(x + r, y);
  ctx.arcTo(x + w, y, x + w, y + h, r);
  ctx.arcTo(x + w, y + h, x, y + h, r);
  ctx.arcTo(x, y + h, x, y, r);
  ctx.arcTo(x, y, x + w, y, r);
  ctx.closePath();
}

function fitText(ctx, text, maxWidth) {
  if (ctx.measureText(text).width <= maxWidth) return text;
  let trimmed = text;
  while (trimmed.length > 1 && ctx.measureText(`${trimmed}…`).width > maxWidth) trimmed = trimmed.slice(0, -1);
  return `${trimmed}…`;
}

/* ---------- The image ---------- */
async function saveImage() {
  const schedule = currentSchedule();
  if (!schedule) return;
  if (document.fonts && document.fonts.ready) await document.fonts.ready;

  const light = window.I18n && I18n.theme === 'light';
  const colors = light ? IMAGE_COLORS.light : IMAGE_COLORS.dark;
  const layout = imageLayout(schedule);

  const canvas = document.createElement('canvas');
  canvas.width = IMAGE.width * IMAGE.scale;
  canvas.height = layout.height * IMAGE.scale;
  const ctx = canvas.getContext('2d');
  ctx.scale(IMAGE.scale, IMAGE.scale);

  drawImageTitle(ctx, schedule, layout, colors);
  drawImageGrid(ctx, layout, colors);
  ctx.textAlign = 'left';
  schedule.entries.forEach(({ course, section }) => {
    section.meetings.forEach((m) => drawImageBlock(ctx, layout, course, section, m, light));
  });

  const link = document.createElement('a');
  link.download = `academic-ai-schedule-${state.index + 1}.png`;
  link.href = canvas.toDataURL('image/png');
  link.click();
  UI.toast(tr('schedule.imageSaved'));
}

/* Where everything goes: the grid starts at gridTop, its hours at bodyTop. */
function imageLayout(schedule) {
  const { width, pad, headerH, dayHeadH, rowH, timeW } = IMAGE;
  const { start, end } = scheduleBounds(schedule);
  const hours = (end - start) / 60;
  const gridW = width - pad * 2;
  const colW = (gridW - timeW) / DAY_COUNT;
  const gridTop = pad + headerH;
  const bodyTop = gridTop + dayHeadH;
  const bottom = bodyTop + hours * rowH;
  return {
    start, hours, gridW, colW, gridTop, bodyTop, bottom,
    height: bottom + pad,
    timeX: pad + DAY_COUNT * colW + timeW / 2,   // middle of the time column
  };
}

function drawImageTitle(ctx, schedule, { height }, colors) {
  const { width, pad } = IMAGE;
  ctx.fillStyle = colors.bg;
  ctx.fillRect(0, 0, width, height);
  ctx.fillStyle = colors.title;
  ctx.font = `700 18px ${IMAGE_FONT}`;
  ctx.fillText(tr('schedule.imageTitle'), pad, pad + 18);

  const credits = schedule.entries.reduce((sum, e) => sum + e.course.credits, 0);
  ctx.fillStyle = colors.muted;
  ctx.font = `500 12px ${IMAGE_FONT}`;
  ctx.fillText(
    tr('schedule.imageSub', { i: state.index + 1, n: state.schedules.length, credits }) +
    schedule.entries.map((e) => `${e.course.code} ${e.section.id} (CRN ${e.section.crn})`).join('  ·  '),
    pad, pad + 40
  );
}

function drawImageGrid(ctx, { start, hours, gridW, colW, gridTop, bodyTop, bottom, timeX }, colors) {
  const { pad, rowH } = IMAGE;

  // Frame
  roundRect(ctx, pad, gridTop, gridW, bottom - gridTop, 12);
  ctx.fillStyle = colors.frame;
  ctx.fill();
  ctx.strokeStyle = colors.line;
  ctx.lineWidth = 1;
  ctx.stroke();

  // Column headers
  ctx.textAlign = 'center';
  ctx.font = `600 12px ${IMAGE_FONT}`;
  ctx.fillStyle = colors.day;
  for (let d = 0; d < DAY_COUNT; d++) {
    ctx.fillText(dayName(d), pad + d * colW + colW / 2, gridTop + 23);
  }
  ctx.fillStyle = colors.muted;
  ctx.font = `600 11px ${IMAGE_MONO}`;
  ctx.fillText(tr('schedule.imageTime'), timeX, gridTop + 23);

  // Lines between the days and the hours
  ctx.beginPath();
  for (let d = 1; d <= DAY_COUNT; d++) {
    ctx.moveTo(pad + d * colW + 0.5, gridTop);
    ctx.lineTo(pad + d * colW + 0.5, bottom);
  }
  for (let h = 0; h < hours; h++) {
    const y = bodyTop + h * rowH + 0.5;
    ctx.moveTo(pad, y);
    ctx.lineTo(pad + gridW, y);
  }
  ctx.stroke();

  // Hours
  ctx.font = `700 11px ${IMAGE_MONO}`;
  for (let h = 0; h < hours; h++) {
    ctx.fillText(formatTime(start + h * 60), timeX, bodyTop + h * rowH + rowH / 2 + 4);
  }
}

function drawImageBlock(ctx, { start, colW, bodyTop }, course, section, m, light) {
  const { pad, rowH } = IMAGE;
  const lecture = m.type === 'Lecture';
  const x = pad + m.day * colW + 4;
  const y = bodyTop + ((m.start - start) / 60) * rowH + 3;
  const w = colW - 8;
  const h = ((m.end - m.start) / 60) * rowH - 6;

  roundRect(ctx, x, y, w, h, 8);
  ctx.fillStyle = hexToRgba(course.color, lecture ? 0.16 : 0.09);
  ctx.fill();
  ctx.strokeStyle = hexToRgba(course.color, lecture ? 0.85 : 0.55);
  ctx.stroke();

  ctx.fillStyle = light ? mixWithBlack(course.color, 0.55) : mixWithWhite(course.color, 0.55);
  ctx.font = `700 11px ${IMAGE_FONT}`;
  const title = lecture ? `${course.short} · ${section.id}` : `${course.short} ${typeLabel(m.type)} · ${section.id}`;
  ctx.fillText(fitText(ctx, title, w - 16), x + 8, y + 16);

  ctx.font = `500 10px ${IMAGE_MONO}`;
  const room = m.room ? `  ${tr('schedule.rm', { room: m.room })}` : '';
  ctx.fillText(`${formatTime(m.start)}-${formatTime(m.end)}${room}`, x + 8, Math.min(y + h - 8, y + 32));
}
