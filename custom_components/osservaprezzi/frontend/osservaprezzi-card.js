const DOMAIN = 'osservaprezzi';
const CARD = 'osservaprezzi-card';
const EDITOR = 'osservaprezzi-card-editor';
const DEFAULTS = {show_logo: true, show_name: true, show_address: true, show_status: true, show_trend: true, show_rank: true};
const FUEL_KEYS = new Set(['fuel_price_self', 'fuel_price_served']);

const TEXTS = {
  en: {
    device: 'Station',
    fuels: 'Fuels to show (none selected = all)',
    show_logo: 'Show the logo',
    show_name: 'Show the name',
    show_address: 'Show the address',
    show_status: 'Show whether it is open',
    open: 'Open',
    closed: 'Closed',
    opens: 'opens',
    closes: 'closes',
    show_trend: 'Show price changes and old prices',
    up: 'Price up',
    down: 'Price down',
    stale: 'Price older than 7 days',
    show_rank: 'Show the position among your stations',
    rank: 'Position among your stations',
    cheapest: 'Cheapest of your stations',
    missing: 'Choose a station in the card options',
    not_found: 'Station not found',
    no_fuels: 'No fuel available',
    self: 'Self',
    served: 'Served',
    description: 'Fuel prices of a station',
  },
  it: {
    device: 'Stazione',
    fuels: 'Carburanti da mostrare (nessuno scelto = tutti)',
    show_logo: 'Mostra il logo',
    show_name: 'Mostra il nome',
    show_address: "Mostra l'indirizzo",
    show_status: 'Mostra se è aperto',
    open: 'Aperto',
    closed: 'Chiuso',
    opens: 'apre',
    closes: 'chiude',
    show_trend: 'Mostra variazioni e prezzi vecchi',
    up: 'Prezzo salito',
    down: 'Prezzo sceso',
    stale: 'Prezzo più vecchio di 7 giorni',
    show_rank: 'Mostra la posizione tra le tue stazioni',
    rank: 'Posizione tra le tue stazioni',
    cheapest: 'La più economica tra le tue stazioni',
    missing: 'Scegli una stazione nelle opzioni della card',
    not_found: 'Stazione non trovata',
    no_fuels: 'Nessun carburante disponibile',
    self: 'Self',
    served: 'Servito',
    description: 'Prezzi dei carburanti di una stazione',
  },
};

// Return a text in the user's language
function translate(hass, key) {
  const language = (hass?.locale?.language || hass?.language || navigator.language || 'en').split('-')[0];
  return (TEXTS[language] || TEXTS.en)[key];
}

// Return the entities of a station
function stationEntities(hass, device) {
  const entities = Object.values(hass.entities || {}).filter((entity) => entity.device_id === device && entity.platform === DOMAIN);
  return {
    logo: entities.find((entity) => entity.entity_id.startsWith('image.'))?.entity_id,
    address: entities.find((entity) => entity.translation_key === 'address')?.entity_id,
    open: entities.find((entity) => entity.translation_key === 'open')?.entity_id,
    change: entities.find((entity) => entity.translation_key === 'next_change')?.entity_id,
    fuels: entities.filter((entity) => FUEL_KEYS.has(entity.translation_key)).map((entity) => entity.entity_id).sort((a, b) => a.localeCompare(b)),
  };
}

// Tell whether a state holds a value
function hasValue(state) {
  return Boolean(state) && !['unavailable', 'unknown'].includes(state.state);
}

class OsservaprezziCard extends HTMLElement {
  // Prepare the card structure
  constructor() {
    super();
    this.attachShadow({mode: 'open'});
  }

  // Return the options editor
  static getConfigElement() {
    return document.createElement(EDITOR);
  }

  // Return the default options
  static getStubConfig(hass) {
    const entity = Object.values(hass?.entities || {}).find((item) => item.platform === DOMAIN && item.device_id);
    return {device: entity?.device_id || '', ...DEFAULTS};
  }

  // Receive the options
  setConfig(config) {
    if (config.fuels !== undefined && !Array.isArray(config.fuels)) {
      throw new Error('"fuels" must be a list of entities');
    }
    this._config = {...DEFAULTS, ...config};
    this._signature = undefined;
    this._render();
  }

  // Receive the Home Assistant state
  set hass(hass) {
    this._hass = hass;
    this._render();
  }

  // Return the height of the card
  getCardSize() {
    return 2 + (this._fuelIds().length || 1);
  }

  // Return the size of the card in sections
  getGridOptions() {
    return {columns: 12, min_columns: 6};
  }

  // Return the fuels to show
  _fuelIds() {
    if (!this._hass || !this._config?.device) {
      return [];
    }
    const {fuels} = stationEntities(this._hass, this._config.device);
    const selected = (this._config.fuels || []).filter((id) => fuels.includes(id));
    return selected.length ? selected : fuels.filter((id) => hasValue(this._hass.states[id]));
  }

  // Return the label of a fuel
  _fuelLabel(id) {
    const state = this._hass.states[id];
    const {fuel_name: name, is_self: self} = state?.attributes || {};
    if (name) {
      return `${name} (${translate(this._hass, self ? 'self' : 'served')})`;
    }
    const label = state?.attributes.friendly_name || id;
    const station = this._hass.devices[this._config.device];
    const prefix = station?.name_by_user || station?.name || '';
    return label.startsWith(prefix) ? label.slice(prefix.length).trim() || label : label;
  }

  // Return the formatted price of a fuel
  _price(id) {
    const state = this._hass.states[id];
    if (!hasValue(state)) {
      return '—';
    }
    const price = Number(state.state).toLocaleString(this._hass.locale?.language, {minimumFractionDigits: 3, maximumFractionDigits: 3});
    return `${price} ${state.attributes.unit_of_measurement || '€'}`;
  }

  // Return whether the station is open and when that changes, in Italian time
  _status(openId, changeId) {
    const open = this._hass.states[openId];
    if (!this._config.show_status || !hasValue(open)) {
      return {};
    }
    const isOpen = open.state === 'on';
    let status = translate(this._hass, isOpen ? 'open' : 'closed');
    const change = this._hass.states[changeId];
    if (hasValue(change)) {
      const language = this._hass.locale?.language;
      const date = new Date(change.state);
      const day = (value) => value.toLocaleDateString(language, {weekday: 'short', timeZone: 'Europe/Rome'});
      const hour = date.toLocaleTimeString(language, {hour: '2-digit', minute: '2-digit', timeZone: 'Europe/Rome'});
      const far = date.getTime() - Date.now() > 86400000 || day(date) !== day(new Date());
      const moment = far ? `${day(date)} ${hour}` : hour;
      status += ` · ${translate(this._hass, isOpen ? 'closes' : 'opens')} ${moment}`;
    }
    return {status, statusId: openId, isOpen};
  }

  // Return the last change of a price and whether it is old
  _trend(id) {
    const state = this._hass.states[id];
    if (!this._config.show_trend || !hasValue(state)) {
      return {};
    }
    const {price_direction: direction, price_delta: delta, price_changed_at: date, price_is_stale: stale} = state.attributes;
    const trend = {stale: stale ? translate(this._hass, 'stale') : undefined};
    if (direction === 'up' || direction === 'down') {
      const language = this._hass.locale?.language;
      const amount = Number(delta).toLocaleString(language, {minimumFractionDigits: 3, maximumFractionDigits: 3, signDisplay: 'always'});
      const day = new Date(date).toLocaleDateString(language);
      trend.direction = direction;
      trend.change = `${translate(this._hass, direction)}: ${amount} € (${day})`;
    }
    return trend;
  }

  // Return the position of a price among the stations
  _rank(id) {
    const state = this._hass.states[id];
    const {rank, stations_compared: count} = state?.attributes || {};
    if (!this._config.show_rank || !hasValue(state) || !rank || !count) {
      return {};
    }
    const description = translate(this._hass, rank === 1 ? 'cheapest' : 'rank');
    return {rank: `${rank}/${count}`, rankTitle: `${description}: ${rank}/${count}`, best: rank === 1};
  }

  // Create an icon with a description
  _icon(className, icon, description) {
    const element = this._element('ha-icon', className);
    element.setAttribute('icon', icon);
    element.setAttribute('role', 'img');
    element.setAttribute('aria-label', description);
    element.title = description;
    return element;
  }

  // Open the details of an entity
  _moreInfo(entityId) {
    this.dispatchEvent(new CustomEvent('hass-more-info', {bubbles: true, composed: true, detail: {entityId}}));
  }

  // Collect the data to show
  _view() {
    const {device} = this._config;
    if (!device) {
      return {message: translate(this._hass, 'missing')};
    }
    const station = this._hass.devices?.[device];
    if (!station) {
      return {message: translate(this._hass, 'not_found')};
    }
    const {logo, address, open, change} = stationEntities(this._hass, device);
    const logoState = this._hass.states[logo];
    const addressState = this._hass.states[address];
    return {
      logo: this._config.show_logo && hasValue(logoState) ? logoState.attributes.entity_picture : undefined,
      name: this._config.show_name ? station.name_by_user || station.name : undefined,
      address: this._config.show_address && hasValue(addressState) ? addressState.state : undefined,
      addressId: address,
      ...this._status(open, change),
      fuels: this._fuelIds().map((id) => ({id, label: this._fuelLabel(id), price: this._price(id), ...this._trend(id), ...this._rank(id)})),
      empty: translate(this._hass, 'no_fuels'),
    };
  }

  // Create an element with a text
  _element(tag, className, text) {
    const element = document.createElement(tag);
    element.className = className;
    if (text !== undefined) {
      element.textContent = text;
    }
    return element;
  }

  // Make an element open the details of an entity
  _clickable(element, entityId) {
    element.tabIndex = 0;
    element.setAttribute('role', 'button');
    element.addEventListener('click', () => this._moreInfo(entityId));
    element.addEventListener('keydown', (event) => {
      if (event.key === 'Enter' || event.key === ' ') {
        event.preventDefault();
        this._moreInfo(entityId);
      }
    });
  }

  // Draw the card only when its data changes
  _render() {
    if (!this._config || !this._hass) {
      return;
    }
    const view = this._view();
    const signature = JSON.stringify(view);
    if (signature === this._signature) {
      return;
    }
    this._signature = signature;

    const card = document.createElement('ha-card');
    if (view.message) {
      card.append(this._element('div', 'message', view.message));
    } else {
      this._renderStation(card, view);
    }
    const style = document.createElement('style');
    style.textContent = STYLE;
    this.shadowRoot.replaceChildren(style, card);
  }

  // Draw the station
  _renderStation(card, view) {
    if (view.logo || view.name || view.address || view.status) {
      const header = this._element('div', 'header');
      if (view.logo) {
        const logo = this._element('img', 'logo');
        logo.src = view.logo;
        logo.alt = '';
        header.append(logo);
      }
      const info = this._element('div', 'info');
      if (view.name) {
        info.append(this._element('div', 'name', view.name));
      }
      if (view.address) {
        const address = this._element('div', 'address', view.address);
        this._clickable(address, view.addressId);
        info.append(address);
      }
      if (view.status) {
        const status = this._element('div', `status ${view.isOpen ? 'open' : 'closed'}`, view.status);
        this._clickable(status, view.statusId);
        info.append(status);
      }
      header.append(info);
      card.append(header);
    }
    if (!view.fuels.length) {
      card.append(this._element('div', 'message', view.empty));
    }
    view.fuels.forEach((fuel) => {
      const row = this._element('div', 'fuel');
      const value = this._element('span', 'value');
      if (fuel.stale) {
        value.append(this._icon('stale', 'mdi:clock-alert-outline', fuel.stale));
      }
      if (fuel.direction) {
        value.append(this._icon(fuel.direction, `mdi:arrow-${fuel.direction}`, fuel.change));
      }
      if (fuel.rank) {
        const rank = this._element('span', fuel.best ? 'rank best' : 'rank', fuel.rank);
        rank.title = fuel.rankTitle;
        rank.setAttribute('aria-label', fuel.rankTitle);
        value.append(rank);
      }
      value.append(this._element('span', 'price', fuel.price));
      row.append(this._element('span', 'label', fuel.label), value);
      this._clickable(row, fuel.id);
      card.append(row);
    });
  }
}

const STYLE = `
  ha-card {
    box-sizing: border-box;
    padding: 16px;
    height: 100%;
  }
  .header {
    align-items: center;
    margin-bottom: 8px;
    display: flex;
    gap: 16px;
  }
  .logo {
    object-fit: contain;
    flex: 0 0 48px;
    height: 48px;
    width: 48px;
  }
  .info {
    min-width: 0;
  }
  .name {
    color: var(--primary-text-color);
    overflow-wrap: anywhere;
    font-weight: 500;
    font-size: 18px;
  }
  .address {
    color: var(--secondary-text-color);
    font-size: 14px;
    cursor: pointer;
  }
  .status {
    font-size: 14px;
    cursor: pointer;
  }
  .status.open {
    color: var(--success-color);
  }
  .status.closed {
    color: var(--error-color);
  }
  .fuel {
    border-top: 1px solid var(--divider-color);
    justify-content: space-between;
    cursor: pointer;
    padding: 8px 0;
    display: flex;
    gap: 16px;
  }
  .fuel:first-child {
    border-top: none;
  }
  .value {
    align-items: center;
    display: flex;
    gap: 4px;
  }
  .value ha-icon {
    --mdc-icon-size: 18px;
  }
  .up {
    color: var(--error-color);
  }
  .down {
    color: var(--success-color);
  }
  .stale {
    color: var(--warning-color);
  }
  .rank {
    border: 1px solid var(--divider-color);
    font-variant-numeric: tabular-nums;
    color: var(--secondary-text-color);
    border-radius: 8px;
    font-size: 12px;
    padding: 0 6px;
  }
  .rank.best {
    border-color: var(--success-color);
    color: var(--success-color);
  }
  .price {
    font-variant-numeric: tabular-nums;
    white-space: nowrap;
    font-weight: 500;
  }
  .message {
    color: var(--secondary-text-color);
  }
`;

class OsservaprezziCardEditor extends HTMLElement {
  // Receive the options
  setConfig(config) {
    this._config = config;
    this._render();
  }

  // Receive the Home Assistant state
  set hass(hass) {
    this._hass = hass;
    this._render();
  }

  // Return the fields of the editor
  _schema() {
    const schema = [{name: 'device', required: true, selector: {device: {integration: DOMAIN}}}];
    const fuels = this._config.device ? stationEntities(this._hass, this._config.device).fuels : [];
    if (fuels.length) {
      schema.push({name: 'fuels', selector: {entity: {multiple: true, include_entities: fuels}}});
    }
    Object.keys(DEFAULTS).forEach((name) => schema.push({name, selector: {boolean: {}}}));
    return schema;
  }

  // Send the new options to the dashboard
  _changed(value) {
    const config = {...value};
    if (config.device !== this._config.device || !config.fuels?.length) {
      delete config.fuels;
    }
    this._config = config;
    this.dispatchEvent(new CustomEvent('config-changed', {bubbles: true, composed: true, detail: {config}}));
    this._render();
  }

  // Draw the editor
  _render() {
    if (!this._config || !this._hass) {
      return;
    }
    if (!this._form) {
      this._form = document.createElement('ha-form');
      this._form.computeLabel = (field) => translate(this._hass, field.name);
      this._form.addEventListener('value-changed', (event) => {
        event.stopPropagation();
        this._changed(event.detail.value);
      });
      this.append(this._form);
    }
    const schema = this._schema();
    const signature = JSON.stringify(schema);
    if (signature !== this._signature) {
      this._signature = signature;
      this._form.schema = schema;
    }
    this._form.hass = this._hass;
    this._form.data = {...DEFAULTS, ...this._config};
  }
}

if (!customElements.get(CARD)) {
  customElements.define(CARD, OsservaprezziCard);
  customElements.define(EDITOR, OsservaprezziCardEditor);
  window.customCards = window.customCards || [];
  window.customCards.push({
    type: CARD,
    name: 'Distributori Carburanti Italia',
    description: translate(undefined, 'description'),
    preview: true,
    documentationURL: 'https://github.com/lnx85/osservaprezzi',
    getEntitySuggestion: (hass, entityId) => {
      const entity = hass.entities?.[entityId];
      if (entity?.platform !== DOMAIN || !entity.device_id) {
        return null;
      }
      return {config: {type: `custom:${CARD}`, device: entity.device_id}};
    },
  });
}
