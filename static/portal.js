'use strict';

(() => {
  const byId = (id) => document.getElementById(id);
  const csrf = document.querySelector('meta[name="csrf-token"]').content;
  const assistant = byId('asistente');
  const input = byId('chat-input');
  const inputLabel = byId('chat-label');
  const inputHint = byId('chat-hint');
  const scroll = byId('chat-scroll');
  const choices = byId('choices');
  const log = byId('messages');
  const dialog = byId('access');
  const net = byId('network');
  const blank = {active: false, messages: [], options: [], appointments: [], stage: 'menu'};
  const chatField = {
    label: inputLabel.textContent, placeholder: input.placeholder, hint: inputHint.textContent,
    mode: 'text', autocomplete: 'off', capitals: 'sentences'
  };
  const bookingFields = {
    name: {
      label: 'Nombre del paciente', placeholder: 'Tu nombre y apellido',
      hint: 'Escribe el nombre que debe aparecer en la cita.',
      mode: 'text', autocomplete: 'name', capitals: 'words'
    },
    email: {
      label: 'Correo electrónico de contacto', placeholder: 'nombre@ejemplo.com',
      hint: 'Recibirás un código para verificar tu correo antes de agendar.',
      mode: 'email', autocomplete: 'email', capitals: 'none'
    },
    mobile: {
      label: 'Número de celular de contacto', placeholder: 'Tu número de celular',
      hint: 'Lo guardaremos como dato de contacto. Incluye el indicativo si no es de Colombia.',
      mode: 'tel', autocomplete: 'tel', capitals: 'none'
    },
    book_confirm: {
      label: 'Verificación del correo', placeholder: 'Pulsa «Enviar código» para continuar',
      hint: 'La cita se agenda después de validar el código recibido por correo electrónico.',
      mode: 'text', autocomplete: 'off', capitals: 'none'
    },
    verify_whatsapp: {
      label: 'Código recibido por correo electrónico', placeholder: 'Código de correo de 6 dígitos',
      hint: 'Solo debes verificar tu correo electrónico para confirmar la cita.',
      mode: 'numeric', autocomplete: 'one-time-code', capitals: 'none'
    },
    verify_email: {
      label: 'Código recibido por correo electrónico', placeholder: 'Código de correo de 6 dígitos',
      hint: 'Revisa tu correo y, si hace falta, la carpeta de correo no deseado.',
      mode: 'numeric', autocomplete: 'one-time-code', capitals: 'none'
    }
  };
  let state = blank;
  let busy = false;
  let revision = 0;
  let polling = false;
  let pending = null;
  let renderedChoices = '';
  let renderedVisits = '';

  function element(tag, className, value) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (value !== undefined) node.textContent = value;
    return node;
  }

  function action(label, command) {
    const button = element('button', '', label);
    button.type = 'button';
    button.dataset.command = command;
    return button;
  }

  function status(message = '', retry = false) {
    net.replaceChildren();
    net.hidden = !message;
    if (!message) return;
    net.append(document.createTextNode(message));
    if (retry) {
      const button = element('button', 'text-btn', 'Reintentar');
      button.type = 'button';
      button.addEventListener('click', () => { if (pending) send(pending.text); });
      net.append(' ', button);
    }
  }

  async function api(endpoint, body) {
    const controller = new AbortController();
    const timeout = window.setTimeout(() => controller.abort(), 18000);
    const config = {credentials: 'same-origin', cache: 'no-store', signal: controller.signal, headers: {Accept: 'application/json'}};
    if (body !== undefined) {
      config.method = 'POST';
      config.headers['Content-Type'] = 'application/json';
      config.headers['X-CSRFToken'] = csrf;
      config.body = JSON.stringify(body);
    }
    try {
      const response = await fetch(`/pacientes/${endpoint}`, config);
      const data = await response.json().catch(() => ({}));
      if (!response.ok || !Object.keys(data).length) {
        const fallback = response.status === 400 ? 'Actualiza la página y vuelve a intentarlo.' : 'El consultorio no respondió. Vuelve a intentarlo.';
        const error = new Error(data.error || fallback);
        error.status = response.status;
        throw error;
      }
      return data;
    } catch (error) {
      if (error instanceof TypeError || error.name === 'AbortError') throw new Error('No se pudo conectar. Comprueba tu conexión.');
      throw error;
    } finally { window.clearTimeout(timeout); }
  }

  function displayPane(visits) {
    byId('visits-pane').hidden = !visits;
    byId('chat-pane').hidden = visits;
    byId('chat-tab').setAttribute('aria-pressed', String(!visits));
    byId('visits-tab').setAttribute('aria-pressed', String(visits));
  }

  function showChat(jump) {
    displayPane(false);
    if (jump) assistant.scrollIntoView({block: 'center', behavior: 'instant'});
  }

  // Los atajos del catálogo usan identificadores estables. En el historial se lee el nombre publicado.
  const catalogLabels = new Map();
  for (const control of document.querySelectorAll('.service [data-command], .plans [data-command]')) {
    const title = control.closest('article').querySelector('h3').textContent.trim();
    const label = control.closest('.service') ? 'Ver horarios de ' : 'Consultar ';
    catalogLabels.set(control.dataset.command, label + title);
  }

  function patientMessage(value) {
    const doctor = /^(ELEGIR PROFESIONAL|VER DOCTOR) (\d+)$/i.exec(value);
    if (doctor) {
      if (doctor[2] === '0') return 'Cualquier profesional';
      const name = document.querySelector(`[data-professional="${doctor[2]}"] h3`)?.textContent.trim();
      return name || 'Seleccioné un profesional del directorio';
    }
    const booking = /^AGENDAR PROFESIONAL (\d+) SERVICIO (\d+) HORA (\d{4})-(\d{2})-(\d{2})T(\d{2}:\d{2})$/i.exec(value);
    if (!booking) return catalogLabels.get(value.toUpperCase()) || value;
    const [, person, service, year, month, day, hour] = booking;
    const name = document.querySelector(`[data-professional="${person}"] h3`)?.textContent;
    const title = document.querySelector(`[data-service-id="${service}"] h3`)?.textContent;
    return `Quiero reservar ${title || 'una cita'}${name ? ' con ' + name : ''} el ${day}/${month}/${year} a las ${hour}.`;
  }

  function initDirectory() {
    const grid = byId('directory-grid');
    if (!grid) return;
    const cards = [...grid.querySelectorAll('[data-professional]')];
    const query = byId('directory-query');
    const service = byId('directory-service');
    const more = byId('directory-more');
    const pageSize = 6;
    let visibleLimit = pageSize;
    const prepare = value => value.normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLocaleLowerCase('es');
    const entries = cards.map(card => ({
      card,
      text: prepare(card.querySelector('.professional-heading div').textContent),
      services: card.dataset.services.split(' ')
    }));

    function filter() {
      const terms = prepare(query.value).trim().split(/\s+/).filter(Boolean);
      let matched = 0;
      entries.forEach(({card, text, services}) => {
        const match = (!service.value || services.includes(service.value)) && terms.every(word => text.includes(word));
        if (match) matched++;
        card.hidden = !match || matched > visibleLimit;
      });
      byId('directory-count').textContent = matched === 1 ? '1 profesional' : `${matched} profesionales`;
      byId('directory-empty').hidden = matched !== 0;
      more.hidden = matched <= visibleLimit;
      if (!more.hidden) more.textContent = `Ver más profesionales (${matched - visibleLimit})`;
    }
    function resetPage() {
      visibleLimit = pageSize;
      filter();
    }
    query.addEventListener('input', resetPage);
    service.addEventListener('change', resetPage);
    more.addEventListener('click', () => {
      const previouslyHidden = cards.filter(card => card.hidden);
      visibleLimit += pageSize;
      filter();
      previouslyHidden.find(card => !card.hidden)?.querySelector('button')?.focus();
    });
    byId('directory-reset').addEventListener('click', () => {
      query.value = '';
      service.value = '';
      resetPage();
      query.focus();
    });
    byId('directory-tools').hidden = false;
    filter();

    const picker = byId('schedule-picker');
    const pickerService = byId('schedule-service');
    const dateInput = byId('schedule-date');
    const scheduleStatus = byId('schedule-status');
    const slots = byId('schedule-slots');
    const expand = byId('schedule-more');
    const retry = byId('schedule-retry');
    const nextDate = byId('schedule-next-available');
    let professionalId = '';
    let request;
    let times = [];

    function renderTimes(showAll) {
      slots.replaceChildren();
      const groups = new Map();
      for (const slot of times) {
        const hour = Number(slot.hora.slice(0,2));
        const period = hour < 12 ? 'Mañana' : hour < 18 ? 'Tarde' : 'Noche';
        if (!groups.has(period)) groups.set(period, []);
        groups.get(period).push(slot);
      }
      let extra = 0;
      groups.forEach((group, period) => {
        const field = element('fieldset');
        field.append(element('legend', '', period));
        const buttons = element('div', 'time-grid');
        const displayed = showAll ? group : group.slice(0,6);
        extra += group.length - displayed.length;
        for (const slot of displayed) {
          const button = action(slot.hora, `AGENDAR PROFESIONAL ${professionalId} SERVICIO ${pickerService.value} HORA ${slot.inicio}`);
          button.setAttribute('aria-label', `Continuar con el horario de las ${slot.hora}`);
          buttons.append(button);
        }
        field.append(buttons);
        slots.append(field);
      });
      expand.hidden = !extra;
      if (extra) expand.textContent = `Ver ${extra} horarios más`;
      byId('schedule-hint').hidden = times.length === 0;
    }

    async function loadTimes() {
      request?.abort();
      request = new AbortController();
      const current = request;
      const day = dateInput.value;
      retry.hidden = true;
      nextDate.hidden = true;
      times = [];
      renderTimes(false);
      picker.querySelector('[data-day-step="-1"]').disabled = !day || day <= dateInput.min;
      picker.querySelector('[data-day-step="1"]').disabled = !day || day >= dateInput.max;
      if (!dateInput.validity.valid) {
        scheduleStatus.textContent = 'Escoge una fecha dentro del período de reserva.';
        return;
      }
      scheduleStatus.textContent = 'Consultando la agenda…';
      const params = new URLSearchParams({profesional: professionalId, servicio: pickerService.value, fecha: day});
      const timeout = window.setTimeout(() => current.abort(), 15000);
      try {
        const result = await fetch('/pacientes/disponibilidad?' + params, {
          credentials: 'same-origin', cache: 'no-store', signal: current.signal, headers: {Accept: 'application/json'}
        });
        const data = await result.json();
        if (request !== current || !picker.open) return;
        if (!result.ok || !Array.isArray(data.horarios) || data.fecha !== day) throw new Error('Agenda no disponible');
        times = data.horarios;
        scheduleStatus.textContent = times.length
          ? `${times.length} ${times.length === 1 ? 'horario libre' : 'horarios libres'} · ${data.zona.replaceAll('_',' ')}`
          : 'No hay horarios libres para esta fecha.';
        if (!times.length && /^\d{4}-\d{2}-\d{2}$/.test(data.siguiente_fecha || '')) {
          nextDate.dataset.date = data.siguiente_fecha;
          const label = new Intl.DateTimeFormat('es-CO', {weekday:'long',day:'numeric',month:'long',timeZone:'UTC'})
            .format(new Date(data.siguiente_fecha + 'T12:00:00Z'));
          nextDate.textContent = `Consultar el ${label}`;
          nextDate.hidden = false;
        }
        renderTimes(false);
      } catch {
        if (request !== current || !picker.open) return;
        scheduleStatus.textContent = 'No pudimos consultar la agenda. Inténtalo de nuevo.';
        retry.hidden = false;
      } finally {
        window.clearTimeout(timeout);
      }
    }

    grid.addEventListener('click', event => {
      const opener = event.target.closest('[data-show-schedule]');
      if (!opener) return;
      const card = opener.closest('[data-professional]');
      professionalId = card.dataset.professional;
      byId('schedule-professional').textContent = card.querySelector('h3').textContent;
      pickerService.replaceChildren();
      for (const offer of card.querySelectorAll('[data-offer-id]')) {
        const option = new Option(`${offer.textContent} · ${offer.dataset.duration} min`, offer.dataset.offerId);
        pickerService.add(option);
      }
      if (service.value) pickerService.value = service.value;
      dateInput.value = picker.dataset.today;
      picker.showModal();
      loadTimes();
    });
    pickerService.addEventListener('change', loadTimes);
    dateInput.addEventListener('change', loadTimes);
    picker.addEventListener('click', event => {
      const offset = event.target.closest('[data-day-step]');
      if (!offset) return;
      if (offset.dataset.dayStep === '1') dateInput.stepUp(); else dateInput.stepDown();
      loadTimes();
    });
    expand.addEventListener('click', () => {
      const before = new Set([...slots.querySelectorAll('[data-command]')].map(button => button.dataset.command));
      renderTimes(true);
      [...slots.querySelectorAll('[data-command]')].find(button => !before.has(button.dataset.command))?.focus();
    });
    nextDate.addEventListener('click', () => { dateInput.value = nextDate.dataset.date; loadTimes(); });
    retry.addEventListener('click', loadTimes);
    byId('schedule-close').addEventListener('click', () => picker.close());
    picker.addEventListener('close', () => { request?.abort(); request = null; });
  }

  function initFaqSearch() {
    const input = byId('faq-search');
    if (!input) return;
    const normalize = value => value.normalize('NFD').replace(/[\u0300-\u036f]/g, '')
      .toLocaleLowerCase('es').replace(/[^a-z0-9]+/g, ' ').trim();
    const entries = [...byId('preguntas').querySelectorAll('[data-faq]')].map(node => ({
      node, text: normalize(node.textContent)
    }));
    const more = byId('faq-more');
    const reset = byId('faq-reset');
    let limit = 6;

    function render() {
      const words = normalize(input.value).split(' ').filter(Boolean);
      let matches = 0;
      for (const {node, text} of entries) {
        const found = words.every(word => text.includes(word));
        if (found) matches++;
        node.hidden = !found || (!words.length && matches > limit);
      }
      more.hidden = !!words.length || matches <= limit;
      reset.hidden = !input.value;
      byId('faq-count').textContent = words.length
        ? (matches ? `${matches} ${matches === 1 ? 'respuesta encontrada' : 'respuestas encontradas'}` : 'Sin resultados. Prueba con otra palabra.')
        : `Mostrando ${Math.min(limit, entries.length)} de ${entries.length} preguntas`;
    }
    input.addEventListener('input', () => { limit = 6; render(); });
    more.addEventListener('click', () => {
      const next = entries[limit];
      limit += 6;
      render();
      next?.node.querySelector('summary').focus();
    });
    reset.addEventListener('click', () => {
      input.value = '';
      limit = entries.length;
      render();
      input.focus();
    });
    function openLinkedQuestion() {
      const index = entries.findIndex(({node}) => '#' + node.id === window.location.hash);
      if (index < 0) return;
      input.value = '';
      limit = Math.max(limit, index + 1);
      render();
      entries[index].node.open = true;
      entries[index].node.scrollIntoView({block: 'start'});
    }
    input.closest('.faq-tools').hidden = false;
    render();
    openLinkedQuestion();
    window.addEventListener('hashchange', openLinkedQuestion);
  }

  function renderMessages(messages, options) {
    const keep = new Set(messages.map(message => String(message.id)));
    for (const row of Array.from(log.children)) if (!keep.has(row.dataset.id)) row.remove();
    const rows = new Map(Array.from(log.children, row => [row.dataset.id, row]));
    const last = messages[messages.length - 1];
    const numbered = options.filter(option => option.display_index || /^\d+$/.test(option.value))
      .map(option => `${option.display_index || option.value}. ${option.label}`);
    const doctorList = options.some(option => option.display_index);
    let changed = false;
    for (const [index, message] of messages.entries()) {
      let value = message.text;
      if (message.role === 'patient') {
        value = patientMessage(value);
        const previous = messages[index - 1];
        if (/^\d{1,5}$/.test(value) && previous?.role === 'assistant') {
          const prefix = value + '. ';
          const option = previous.text.split('\n').find(line => line.startsWith(prefix));
          if (option) value = option.slice(prefix.length);
        }
      }
      if (message === last && message.role === 'assistant' && numbered.length) {
        const removed = new Set([...numbered, 'MENÚ para salir.', 'Escribe MÁS para la página siguiente.', 'Escribe ATRÁS para la página anterior.']);
        if (doctorList) {
          removed.add('Escribe VER TODOS LOS DOCTORES para consultar el equipo completo.');
          removed.add('Escribe VOLVER A MI SERVICIO para regresar a tu selección.');
        }
        const storedDoctorList = doctorList && value.includes('MENÚ para salir.');
        value = value.split('\n').filter(line => !removed.has(line.trim()) &&
          !(storedDoctorList && /^\s*\d+\. /.test(line))).join('\n').trim() || message.text;
        if (storedDoctorList) {
          value = value.replace('¿Con quién te gustaría atenderte? También puedes decir «cualquiera».', 'Elige tu profesional.');
        }
      }
      let row = rows.get(String(message.id));
      if (!row) {
        row = element('div', 'msg');
        row.dataset.id = String(message.id);
        row.classList.add(message.role === 'patient' ? 'patient' : message.role === 'staff' ? 'staff' : 'assistant-message');
        const author = message.role === 'patient' ? 'Tú' : message.role === 'staff' ? 'Recepción' : 'DentiGO';
        const caption = element('span', 'msg-label', author);
        if (message.at) {
          const at = new Date(message.at);
          if (!Number.isNaN(at.getTime())) caption.append(' · ', at.toLocaleTimeString('es-CO', {hour: '2-digit', minute: '2-digit'}));
        }
        row.append(caption, element('p', 'bubble', value));
        log.append(row);
        changed = true;
      } else if (row.lastChild.textContent !== value) {
        row.lastChild.textContent = value;
      }
    }
    return changed;
  }

  function renderChoices() {
    const signature = JSON.stringify([state.active, state.registered, state.stage, state.options, !!state.appointments.length]);
    if (signature === renderedChoices) return;
    renderedChoices = signature;
    if (choices.contains(document.activeElement)) scroll.focus({preventScroll: true});
    choices.replaceChildren();
    if (!state.active) return;
    const doctors = state.options.filter(option => option.display_index && option.value !== 'ELEGIR PROFESIONAL 0');
    if (doctors.length) {
      const list = element('div', 'doctor-options');
      list.setAttribute('role', 'group');
      list.setAttribute('aria-label', state.stage === 'professional' ? 'Profesionales para este servicio' : 'Directorio de doctores');
      for (const option of doctors) {
        const button = action(option.label, option.value);
        const [name, specialty] = option.label.split(' · ');
        button.replaceChildren(element('strong', '', name));
        if (specialty) button.append(element('small', '', specialty));
        list.append(button);
      }
      choices.append(list);
    }
    for (const option of state.options) {
      if (!doctors.includes(option)) choices.append(action(option.label, option.value));
    }
    if (state.stage === 'menu' && state.registered) {
      const payments = element('a', 'text-btn', 'Ver mis pagos');
      payments.href = '/pacientes/mis-pagos';
      choices.append(payments);
    }
    if (state.stage === 'menu' && state.appointments.length && !state.registered) {
      const saveKey = element('button', '', 'Guardar mi clave de acceso');
      saveKey.type = 'button';
      saveKey.dataset.access = '';
      saveKey.setAttribute('aria-haspopup', 'dialog');
      choices.append(saveKey);
    }
    if (state.stage === 'date') {
      const form = element('form', 'choice-date');
      const picker = element('input');
      picker.type = 'date';
      picker.required = true;
      picker.setAttribute('aria-label', 'Otra fecha para la cita');
      const submit = element('button', '', 'Buscar fecha');
      submit.type = 'submit';
      form.append(picker, submit);
      form.addEventListener('submit', event => { event.preventDefault(); if (picker.value) send(picker.value); });
      choices.append(form);
    }
  }

  function formatVisit(iso) {
    const date = new Date(iso);
    return Number.isNaN(date.getTime()) ? iso : date.toLocaleString('es-CO', {weekday: 'long', day: 'numeric', month: 'long', year: 'numeric', hour: 'numeric', minute: '2-digit'});
  }

  function renderVisits() {
    const items = state.appointments;
    const signature = JSON.stringify([state.active, state.registered, items, state.timezone]);
    if (signature === renderedVisits) return;
    renderedVisits = signature;
    const list = byId('visits-list');
    list.replaceChildren();
    const count = byId('visit-count');
    count.hidden = !items.length;
    count.textContent = String(items.length);
    const access = byId('visits-pane').querySelector('[data-access]');
    access.textContent = state.registered ? 'Ir a mi cuenta de paciente' : state.active ? 'Guardar mi clave de acceso' : 'Recuperar mis citas con una clave';
    if (!items.length) {
      list.append(element('h3', '', state.active ? 'Sin próximas citas' : 'Tus próximas citas'));
      list.append(element('p', 'visits-empty', state.active ? 'Las citas que reserves desde este portal aparecerán aquí.' : 'Puedes agendar tu primera visita o recuperar las reservas que hiciste desde este portal.'));
      const reserve = action('Agendar una cita', 'AGENDAR');
      reserve.className = 'btn outline';
      list.append(reserve);
      return;
    }
    if (state.timezone) list.append(element('p', 'visits-timezone', `Horario del consultorio · ${state.timezone.replaceAll('_', ' ')}`));
    for (const visit of items) {
      const card = element('article', 'visit-card');
      const actions = element('div', 'visit-actions');
      actions.append(action('Reprogramar', `REPROGRAMAR CITA ${visit.code}`), action('Cancelar', `CANCELAR CITA ${visit.code}`));
      const calendar = element('a', 'calendar-file', 'Añadir al calendario');
      calendar.href = `/pacientes/citas/${encodeURIComponent(visit.code)}/calendario.ics`;
      calendar.download = `DentiGO-${visit.code}.ics`;
      actions.append(calendar);
      card.append(element('b', '', visit.service), element('p', '', formatVisit(visit.start)), element('p', '', visit.professional), element('p', 'visit-code', `Comprobante ${visit.code}`), actions);
      list.append(card);
    }
  }

  function renderComposer(stage) {
    const field = bookingFields[stage] || chatField;
    inputLabel.textContent = field.label;
    inputHint.textContent = field.hint;
    input.placeholder = field.placeholder;
    input.inputMode = field.mode;
    input.autocomplete = field.autocomplete;
    input.autocapitalize = field.capitals;
    input.spellcheck = field.mode === 'text';
  }

  function apply(next, follow = false) {
    const nearBottom = scroll.scrollHeight - scroll.scrollTop - scroll.clientHeight < 70;
    const wasActive = state.active;
    const previousStage = state.stage;
    // El código se consulta sólo por petición expresa. Nunca conservarlo en el estado del chat.
    state = {
      active: next.active,
      registered: !!next.registered,
      stage: next.stage,
      messages: next.messages,
      options: next.options,
      appointments: next.appointments,
      timezone: next.timezone
    };
    byId('greeting').hidden = !!state.active;
    byId('back-menu').hidden = !state.active || state.stage === 'menu';
    const changed = renderMessages(state.messages, state.options);
    renderChoices();
    renderVisits();
    if (state.stage !== previousStage) renderComposer(state.stage);
    byId('active-access').hidden = !state.active || state.registered;
    byId('recover-form').hidden = !!state.active;
    if ((!state.active && wasActive) || state.registered) clearKey();
    if (changed && (follow || nearBottom || !wasActive)) {
      const last = log.lastElementChild;
      if (last) scroll.scrollTop += last.getBoundingClientRect().top - scroll.getBoundingClientRect().top - 8;
    }
  }

  function markBusy(enabled) {
    busy = enabled;
    assistant.setAttribute('aria-busy', String(enabled));
    byId('compose').querySelector('.send').disabled = enabled;
    for (const control of dialog.querySelectorAll('button:not(#close-access)')) control.disabled = enabled;
  }

  async function refresh() {
    if (busy || polling || document.hidden) return;
    const version = revision;
    polling = true;
    try {
      const update = await api('estado');
      if (version !== revision || busy) return;
      if (state.active && !update.active) status('La sesión terminó. Usa Mi acceso para recuperar tus citas.');
      apply(update);
    } catch (error) {
      if (!busy && version === revision && !pending) status(error.message);
    } finally { polling = false; }
  }

  function newId() {
    if (typeof crypto.randomUUID === 'function') return crypto.randomUUID();
    const bytes = crypto.getRandomValues(new Uint8Array(16));
    bytes[6] = (bytes[6] & 15) | 64;
    bytes[8] = (bytes[8] & 63) | 128;
    const hex = Array.from(bytes, n => n.toString(16).padStart(2, '0')).join('');
    return `${hex.slice(0,8)}-${hex.slice(8,12)}-${hex.slice(12,16)}-${hex.slice(16,20)}-${hex.slice(20)}`;
  }

  async function send(raw, fromComposer = false) {
    const message = raw.trim();
    if (!message || busy) return;
    revision++;
    markBusy(true);
    status('Enviando…');
    if (!pending || pending.text !== message) pending = {text: message, id: newId()};
    try {
      if (!state.active) await api('iniciar', {});
      const update = await api('mensaje', pending);
      if (fromComposer && input.value.trim() === message) input.value = '';
      pending = null;
      apply(update, true);
      status();
    } catch (error) {
      if (error.status === 401) { pending = null; apply(blank); }
      // Reutilizar el identificador permite reintentar sin duplicar una reserva.
      status(error.message, !!pending && (!error.status || error.status >= 500 || error.status === 429));
    } finally { markBusy(false); }
  }

  function clearKey() {
    byId('key').value = '';
    byId('key-box').hidden = true;
    byId('reveal-code').hidden = false;
  }

  byId('chat-tab').addEventListener('click', () => displayPane(false));
  byId('visits-tab').addEventListener('click', () => { displayPane(true); refresh(); });
  byId('back-menu').addEventListener('click', () => send('MENÚ'));
  byId('compose').addEventListener('submit', event => { event.preventDefault(); send(input.value, true); });
  document.addEventListener('click', event => {
    const command = event.target.closest('[data-command]');
    if (command) {
      if (busy) return;
      if (command.closest('#schedule-picker')) byId('schedule-picker').close();
      const inside = assistant.contains(command);
      showChat(!inside);
      if (!inside || byId('visits-pane').contains(command) || byId('greeting').contains(command)) scroll.focus({preventScroll: true});
      send(command.dataset.command);
    } else if (event.target.closest('[data-access]')) {
      if (state.registered) {
        window.location.assign('/pacientes/mi-panel');
        return;
      }
      byId('access-note').textContent = '';
      clearKey();
      if (!dialog.open) dialog.showModal();
      refresh();
    }
  });
  byId('close-access').addEventListener('click', () => dialog.close());
  dialog.addEventListener('close', () => {
    clearKey();
    dialog.querySelector('.leave-details').open = false;
    byId('recover-code').value = '';
    byId('access-note').textContent = '';
  });

  async function accessAction(work) {
    if (busy) return;
    revision++;
    markBusy(true);
    byId('access-note').textContent = 'Un momento…';
    try { await work(); } catch (error) {
      if (error.status === 401) apply(blank);
      byId('access-note').textContent = error.message;
    } finally { markBusy(false); }
  }

  byId('reveal-code').addEventListener('click', () => accessAction(async () => {
    const result = await api('clave', {});
    if (!dialog.open) return;
    byId('key').value = result.recovery_code;
    byId('key-box').hidden = false;
    byId('reveal-code').hidden = true;
    byId('access-note').textContent = '';
    byId('key').focus();
    byId('key').select();
  }));
  byId('copy-code').addEventListener('click', async () => {
    const key = byId('key');
    try {
      await navigator.clipboard.writeText(key.value);
      byId('access-note').textContent = 'Clave copiada.';
    } catch {
      key.focus();
      key.select();
      byId('access-note').textContent = 'Clave seleccionada. Usa la opción Copiar de tu dispositivo.';
    }
  });
  byId('end-session').addEventListener('click', () => accessAction(async () => {
    apply(await api('salir', {}));
    pending = null;
    input.value = '';
    dialog.close();
    status('Este navegador quedó desvinculado.');
  }));
  byId('recover-form').addEventListener('submit', event => {
    event.preventDefault();
    accessAction(async () => {
      apply(await api('recuperar', {code: byId('recover-code').value}), true);
      pending = null;
      dialog.close();
      status('Acceso recuperado.');
    });
  });

  initDirectory();
  initFaqSearch();
  apply(blank);
  async function openFromPatientArea() {
    await refresh();
    const url = new URL(window.location.href);
    const actionName = url.searchParams.get('accion');
    if (!actionName) return;
    const code = url.searchParams.get('cita');
    const commands = new Map([['agendar', 'AGENDAR'], ['recepcion', 'HUMANO'], ['recordatorios', 'RECORDATORIOS']]);
    let command = commands.get(actionName);
    if (['cancelar','reprogramar'].includes(actionName) && state.registered &&
        state.appointments.some(visit => visit.code === code)) {
      command = actionName.toUpperCase() + ' CITA ' + code;
    }
    url.searchParams.delete('accion');
    url.searchParams.delete('cita');
    history.replaceState(null, '', url);
    showChat(true);
    if (!command) {
      status('Abre Mis citas en tu cuenta y selecciona la visita que quieres gestionar.');
    } else if (state.stage === 'human') {
      status('Recepción está atendiendo tu conversación. Para volver al asistente, escribe RETOMAR.');
    } else {
      await send(command);
    }
  }
  openFromPatientArea();
  window.setInterval(() => { if (state.active) refresh(); }, 12000);
  document.addEventListener('visibilitychange', () => { if (!document.hidden) refresh(); });
})();
