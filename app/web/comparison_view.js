// Scale-comparison view: the same-scale drawings and the measured table of the
// reference stations, as written by the project's 02_scale_comparison script.

import { applicationState, projectApiUrl, formatNumber } from './state.js';

// Columns shown from scale_comparison.csv. A column missing in a project's table is skipped.
const TABLE_COLUMNS = [
  { name: 'station_building_footprint_square_meters', label: 'Station building footprint m²', fractionDigits: 0 },
  { name: 'largest_station_building_length_meters', label: 'Station building length m', fractionDigits: 0 },
  { name: 'largest_station_building_width_meters', label: 'Station building width m', fractionDigits: 0 },
  { name: 'platform_area_square_meters', label: 'Platform area m²', fractionDigits: 0 },
  { name: 'surface_track_length_meters', label: 'Surface track length m', fractionDigits: 0 },
  { name: 'underground_track_length_meters', label: 'Underground track length m', fractionDigits: 0 },
  { name: 'built_coverage_ratio_within_500_m', label: 'Built coverage within 500 m', isRatio: true },
  { name: 'platform_count', label: 'Platforms', fractionDigits: 0 },
  { name: 'track_count', label: 'Tracks', fractionDigits: 0 },
  { name: 'daily_passengers', label: 'Daily passengers', fractionDigits: 0, noteColumnName: 'daily_passengers_definition', yearColumnName: 'daily_passengers_year' },
  { name: 'station_building_floor_area_square_meters', label: 'Station floor area m²', fractionDigits: 0 },
  { name: 'site_area_square_meters', label: 'Site area m²', fractionDigits: 0 },
  { name: 'integrated_development_listed_floor_area_square_meters', label: 'Integrated development floor area m²', fractionDigits: 0, noteColumnName: 'integrated_development' },
  // Business districts: measured inside a circle of 1 km radius, then published figures.
  { name: 'built_coverage_ratio_within_1_km', label: 'Built coverage within 1 km', isRatio: true },
  { name: 'building_count_within_1_km', label: 'Buildings', fractionDigits: 0 },
  { name: 'median_building_footprint_square_meters', label: 'Median footprint m²', fractionDigits: 0 },
  { name: 'street_length_kilometers_per_square_kilometer', label: 'Street length km/km²', fractionDigits: 1 },
  { name: 'street_surface_ratio_within_1_km', label: 'Street surface', isRatio: true },
  { name: 'junctions_per_square_kilometer', label: 'Junctions per km²', fractionDigits: 0 },
  { name: 'typical_block_area_square_meters', label: 'Typical block m²', fractionDigits: 0, noteColumnName: 'typical_block_size_meters' },
  { name: 'rail_and_metro_stations_within_1_km', label: 'Rail + metro stations (by name)', fractionDigits: 0 },
  { name: 'buildings_150_m_and_taller_within_1_km', label: 'Buildings ≥ 150 m (map data)', fractionDigits: 0 },
  { name: 'share_of_buildings_with_recorded_height', label: 'Share with recorded height', isRatio: true },
  { name: 'land_area_square_kilometers', label: 'Published land km²', fractionDigits: 2, noteColumnName: 'boundary_definition' },
  { name: 'office_floor_area_square_meters', label: 'Published office floor area m²', fractionDigits: 0, noteColumnName: 'boundary_definition' },
  { name: 'workers', label: 'Published workers', fractionDigits: 0, noteColumnName: 'boundary_definition' },
  { name: 'tallest_building_height_meters', label: 'Tallest building m', fractionDigits: 0, noteColumnName: 'tallest_building_name' },
];
const STATION_NAME_COLUMN = 'station';
const STATION_KEY_COLUMN = 'station_key';

let comparisonData = null;
let shownDrawingIndex = 0;

function createElement(tagName, className, textContent) {
  const element = document.createElement(tagName);
  if (className) {
    element.className = className;
  }
  if (textContent !== undefined) {
    element.textContent = textContent;
  }
  return element;
}

function formatCell(row, column) {
  const rawValue = row[column.name];
  if (rawValue === undefined || rawValue === null || rawValue === '') {
    return '–';
  }
  const numericValue = Number(rawValue);
  if (Number.isNaN(numericValue)) {
    return rawValue;
  }
  if (column.isRatio) {
    return formatNumber(numericValue * 100, 1) + ' %';
  }
  let text = formatNumber(numericValue, column.fractionDigits);
  if (column.yearColumnName && row[column.yearColumnName]) {
    text += ' (' + row[column.yearColumnName] + ')';
  }
  return text;
}

function buildTable() {
  const presentColumns = TABLE_COLUMNS.filter(function isPresent(column) {
    return comparisonData.column_names.indexOf(column.name) >= 0;
  });
  const table = createElement('table', 'comparison-table');
  const headerRow = createElement('tr');
  headerRow.appendChild(createElement('th', '', 'Site'));
  for (const column of presentColumns) {
    headerRow.appendChild(createElement('th', '', column.label));
  }
  table.appendChild(headerRow);
  for (const row of comparisonData.rows) {
    const tableRow = createElement('tr');
    if (row[STATION_KEY_COLUMN] === applicationState.project.site_key) {
      tableRow.className = 'study-site';
    }
    tableRow.appendChild(createElement('td', '', row[STATION_NAME_COLUMN] || row[STATION_KEY_COLUMN] || ''));
    for (const column of presentColumns) {
      const cell = createElement('td', '', formatCell(row, column));
      if (column.noteColumnName && row[column.noteColumnName]) {
        cell.title = row[column.noteColumnName];
      }
      tableRow.appendChild(cell);
    }
    table.appendChild(tableRow);
  }
  return table;
}

function renderComparisonView() {
  const container = document.getElementById('comparison-view');
  container.replaceChildren();
  if (!comparisonData) {
    container.appendChild(createElement('div', 'muted', 'Loading the scale comparison …'));
    return;
  }
  if (!comparisonData.drawings.length && !comparisonData.rows.length) {
    container.appendChild(createElement(
      'div', 'muted',
      'This project has no scale comparison yet. Run 02_scale_comparison/build_scale_comparison.py in the project folder.'
    ));
    return;
  }

  if (comparisonData.drawings.length) {
    shownDrawingIndex = Math.min(shownDrawingIndex, comparisonData.drawings.length - 1);
    const shownDrawing = comparisonData.drawings[shownDrawingIndex];
    const toolbar = createElement('div', 'comparison-toolbar');
    const drawingButtons = createElement('div', 'segmented');
    comparisonData.drawings.forEach(function addDrawingButton(drawing, drawingIndex) {
      const button = createElement('button', drawingIndex === shownDrawingIndex ? 'active' : '', drawing.label);
      button.addEventListener('click', function chooseDrawing() {
        shownDrawingIndex = drawingIndex;
        renderComparisonView();
      });
      drawingButtons.appendChild(button);
    });
    toolbar.appendChild(drawingButtons);
    toolbar.appendChild(createElement(
      'span', 'muted',
      'All sites at the same scale · click the drawing for full size · drawn ' + shownDrawing.modified_time.replace('T', ' ')
    ));
    container.appendChild(toolbar);

    const frame = createElement('div', 'comparison-drawing-frame');
    const image = createElement('img', 'comparison-drawing');
    image.alt = shownDrawing.label + ' scale comparison';
    image.src = shownDrawing.url + '?modified=' + encodeURIComponent(shownDrawing.modified_time);
    image.addEventListener('click', function toggleActualSize() {
      image.classList.toggle('actual-size');
    });
    frame.appendChild(image);
    container.appendChild(frame);
  }

  if (comparisonData.rows.length) {
    container.appendChild(createElement('h2', '', 'Measured and published figures'));
    container.appendChild(buildTable());
    container.appendChild(createElement(
      'div', 'muted',
      'Footprints, lengths and coverage are measured from the map data; counts, passengers and floor areas are published figures. ' +
      'Hover a passenger, development, block or published figure for its definition. "–" means no figure was found.'
    ));
  }
}

export async function showComparisonView() {
  renderComparisonView();
  try {
    const response = await fetch(projectApiUrl('comparison'));
    const payload = await response.json();
    if (!response.ok) {
      throw new Error(payload.error || ('request failed: ' + response.status));
    }
    comparisonData = payload;
    renderComparisonView();
  } catch (loadError) {
    const container = document.getElementById('comparison-view');
    container.replaceChildren(createElement('div', 'muted', 'Could not load the scale comparison: ' + loadError.message));
  }
}
