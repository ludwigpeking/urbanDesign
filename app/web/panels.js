// Side panels: tool palette (the drawing protocol legend), level switcher, element
// properties, layer switches, scale-comparison overlay, technical specifications.

import {
  applicationState, subscribe, notify, levelsFromTopToBottom, elementTypeOf, isElementOnLevel, selectedElement, selectedElements,
  elementColor, rememberForUndo, markSketchChanged, deleteElement, duplicateElement, polygonAreaSquareMeters,
  polylineLengthMeters, elementWidthMeters, formatArea, formatNumber, projectFileUrl, clipboardLabel, deleteElements, duplicateElements,
  selectedReferenceElements, isExistingElementDemolished, setExistingElementsDemolished, demolishedExistingElementIds, adoptExistingElement,
  selectedContextBuildings, isContextBuildingDemolished, setContextBuildingsDemolished, demolishedContextBuildingIds,
  placeTemplateObject,
} from './state.js';
import {
  setActiveTool, setShapeMode, setActiveLevel, requestRender, copySelectionToClipboard, pasteFromClipboard,
} from './canvas_view.js';

const GENERAL_TOOLS = [
  { key: 'select', label: 'Select / edit', shortcut: 'S' },
  { key: 'pan', label: 'Pan', shortcut: 'H' },
  { key: 'measure', label: 'Measure', shortcut: 'U' },
];

const LAYER_SWITCHES = [
  { key: 'sketch', label: 'Sketch (what you draw)', canBeLocked: true },
  { key: 'existingStation', label: 'Existing station (survey)', canBeLocked: true },
  { key: 'existingRail', label: 'Existing platforms + tracks', canBeLocked: true },
  { key: 'aerial', label: 'Aerial photo' },
  { key: 'contextBuildings', label: 'City buildings (OSM)' },
  { key: 'contextRoads', label: 'City roads (OSM)' },
  { key: 'metro', label: 'Metro lines + stations (OSM)' },
  { key: 'otherLevels', label: 'Other levels (faded, under the active level)' },
  { key: 'labels', label: 'Labels' },
  { key: 'grid', label: 'Grid (100 m)' },
];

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

// ---- tool palette -----------------------------------------------------------------------

function createToolButton(toolKey, label, secondaryLabel, shortcut, swatchColor, geometry, description) {
  const button = createElement('button', 'tool-button');
  button.dataset.toolKey = toolKey;
  button.title = description || label;
  if (swatchColor) {
    const swatch = createElement('span', 'tool-swatch ' + geometry);
    swatch.style.borderColor = swatchColor;
    swatch.style.background = geometry === 'polygon' ? swatchColor + '55' : swatchColor;
    button.appendChild(swatch);
  }
  const labelElement = createElement('span', 'tool-label', label);
  if (secondaryLabel) {
    labelElement.appendChild(createElement('small', '', secondaryLabel));
  }
  button.appendChild(labelElement);
  button.appendChild(createElement('span', 'tool-key', shortcut));
  button.addEventListener('click', function chooseTool() { setActiveTool(toolKey); });
  return button;
}

function buildToolPalette() {
  const state = applicationState;
  const generalContainer = document.getElementById('general-tools');
  generalContainer.replaceChildren();
  for (const tool of GENERAL_TOOLS) {
    generalContainer.appendChild(createToolButton(tool.key, tool.label, '', tool.shortcut, null, '', ''));
  }
  const elementContainer = document.getElementById('element-tools');
  elementContainer.replaceChildren();
  let currentGroup = null;
  for (const elementType of state.protocol.element_types) {
    if (elementType.group !== currentGroup) {
      currentGroup = elementType.group;
      elementContainer.appendChild(createElement('h3', '', currentGroup));
    }
    const toolRow = createElement('div', 'tool-row');
    toolRow.appendChild(createToolButton(
      elementType.key, elementType.label, elementType.label_chinese, elementType.shortcut,
      elementType.color, elementType.geometry, elementType.description
    ));
    const visibilityCheckbox = createElement('input', 'element-type-visibility');
    visibilityCheckbox.type = 'checkbox';
    visibilityCheckbox.title = 'Show / hide the drawn ' + elementType.label + ' elements';
    visibilityCheckbox.checked = !state.hiddenElementTypes[elementType.key];
    visibilityCheckbox.addEventListener('change', function toggleElementTypeVisibility() {
      state.hiddenElementTypes[elementType.key] = !visibilityCheckbox.checked;
      notify('layers-changed');
    });
    toolRow.appendChild(visibilityCheckbox);
    const lockButton = createElement('button', 'element-type-lock', 'lock');
    lockButton.title = 'Lock / unlock the drawn ' + elementType.label + ' elements against selecting and editing';
    lockButton.classList.toggle('active', Boolean(state.lockedElementTypes[elementType.key]));
    lockButton.addEventListener('click', function toggleElementTypeLock() {
      state.lockedElementTypes[elementType.key] = !state.lockedElementTypes[elementType.key];
      lockButton.classList.toggle('active', state.lockedElementTypes[elementType.key]);
      notify('layers-changed');
    });
    toolRow.appendChild(lockButton);
    elementContainer.appendChild(toolRow);
  }
  // Buildings with a shape of their own are placed as whole objects.
  const freeStandingTemplates = state.buildingTemplates.filter(function isFreeStanding(template) { return template.is_free_standing; });
  if (freeStandingTemplates.length) {
    elementContainer.appendChild(createElement('h3', '', 'Place an object'));
    for (const template of freeStandingTemplates) {
      const placeButton = createElement('button', 'place-object-button', template.display_name);
      placeButton.title = 'Puts it in the middle of the view on the current level. Drag it to move; turn it with "Rotation" in its properties.';
      placeButton.addEventListener('click', function placeObject() {
        setActiveTool('select');
        placeTemplateObject(template);
        requestRender();
      });
      elementContainer.appendChild(placeButton);
    }
  }
  document.getElementById('show-all-element-types-button').addEventListener('click', function showAndUnlockAllElementTypes() {
    state.hiddenElementTypes = {};
    state.lockedElementTypes = {};
    for (const checkbox of elementContainer.querySelectorAll('.element-type-visibility')) {
      checkbox.checked = true;
    }
    for (const button of elementContainer.querySelectorAll('.element-type-lock')) {
      button.classList.remove('active');
    }
    notify('layers-changed');
  });
  document.getElementById('shape-polygon-button').addEventListener('click', function choosePolygon() { setShapeMode('polygon'); });
  document.getElementById('shape-rectangle-button').addEventListener('click', function chooseRectangle() { setShapeMode('rectangle'); });
}

function refreshToolPalette() {
  const state = applicationState;
  for (const button of document.querySelectorAll('.tool-button')) {
    button.classList.toggle('active', button.dataset.toolKey === state.activeToolKey);
  }
  document.getElementById('shape-polygon-button').classList.toggle('active', state.shapeMode === 'polygon');
  document.getElementById('shape-rectangle-button').classList.toggle('active', state.shapeMode === 'rectangle');
}

// ---- level switcher -----------------------------------------------------------------------

function refreshLevelSwitcher() {
  const state = applicationState;
  const container = document.getElementById('level-switcher');
  container.replaceChildren();
  if (!state.sketch) {
    return;
  }
  for (const level of levelsFromTopToBottom()) {
    const elementCount = state.sketch.elements.filter(function onLevel(element) {
      return element.level_key === level.key && !(elementTypeOf(element) || {}).applies_to_all_levels;
    }).length;
    const button = createElement('button', 'level-button');
    button.classList.toggle('active', level.key === state.activeLevelKey);
    button.title = 'elevation ' + level.elevation_meters + ' m · Shift+↑ / Shift+↓ change the level · Ctrl+Shift+↑ / ↓ move the selection a level up or down';
    button.appendChild(createElement('span', '', level.label));
    button.appendChild(createElement('span', 'level-count', elementCount ? String(elementCount) : ''));
    button.addEventListener('click', function chooseLevel() { setActiveLevel(level.key); });
    container.appendChild(button);
  }
}

// ---- properties ---------------------------------------------------------------------------

function addPropertyRow(container, title, inputElement) {
  const row = createElement('label', 'property-row');
  row.appendChild(createElement('span', '', title));
  row.appendChild(inputElement);
  container.appendChild(row);
  return inputElement;
}

function bindField(inputElement, element, fieldName, valueKind) {
  inputElement.addEventListener('change', function applyFieldChange() {
    rememberForUndo();
    let newValue = inputElement.value;
    if (valueKind === 'number') {
      newValue = inputElement.value === '' ? undefined : Number(inputElement.value);
    } else if (valueKind === 'checkbox') {
      newValue = inputElement.checked;
    }
    if (newValue === undefined || newValue === '') {
      delete element[fieldName];
    } else {
      element[fieldName] = newValue;
    }
    markSketchChanged();
    if (fieldName === 'level_key') {
      setActiveLevel(element.level_key);
      applicationState.selectedElementId = element.id;
    }
    notify('selection-changed');
  });
}

function createTextInput(value) {
  const input = createElement('input');
  input.type = 'text';
  input.value = value === undefined || value === null ? '' : value;
  return input;
}

function createNumberInput(value, step, placeholder) {
  const input = createElement('input');
  input.type = 'number';
  input.step = step;
  input.value = value === undefined || value === null ? '' : value;
  if (placeholder !== undefined) {
    input.placeholder = String(placeholder);
  }
  return input;
}

function createSelect(options, selectedValue) {
  const select = createElement('select');
  for (const option of options) {
    const optionElement = createElement('option', '', option.label);
    optionElement.value = option.value;
    optionElement.selected = option.value === selectedValue;
    select.appendChild(optionElement);
  }
  return select;
}

const MIXED_OPTION_VALUE = '__mixed__';
const TEMPLATE_CATEGORY_LABELS = {
  office: 'Office', residential: 'Residential', department_store: 'Dept. store', retail: 'Retail', stadium: 'Stadium',
};
const TEMPLATE_FRONT_OPTIONS = [
  { value: '0', label: 'as fitted' }, { value: '1', label: 'turned 90°' }, { value: '2', label: 'turned 180°' }, { value: '3', label: 'turned 270°' },
];

function addBuildingTemplateRows(container, elements) {
  // A drawn building can be shown by one of the building templates, fitted to its outline and floor count.
  const state = applicationState;
  const templateOptions = [{ value: '', label: 'none (plain block)' }].concat(state.buildingTemplates.map(function toOption(template) {
    return { value: template.template_key, label: (TEMPLATE_CATEGORY_LABELS[template.category] || template.category) + ' · ' + template.display_name };
  }));
  const sharedTemplate = sharedFieldValue(elements, function readTemplate(element) { return element.building_template || ''; });
  const templateSelect = addPropertyRow(container, 'Template', createSharedSelect(templateOptions, sharedTemplate));
  templateSelect.addEventListener('change', function applyTemplateChoice() {
    if (templateSelect.value === MIXED_OPTION_VALUE) {
      return;
    }
    const chosenTemplate = state.buildingTemplates.find(function matchesKey(template) { return template.template_key === templateSelect.value; }) || null;
    rememberForUndo();
    for (const element of elements) {
      if (!chosenTemplate) {
        delete element.building_template;
        continue;
      }
      element.building_template = chosenTemplate.template_key;
    }
    markSketchChanged();
    notify('selection-changed');
  });
  if (!sharedTemplate.isMixed && !sharedTemplate.value) {
    return;
  }
  const isEveryTemplateFreeStanding = elements.every(function hasFreeStandingTemplate(element) {
    const template = state.buildingTemplates.find(function matchesKey(candidate) { return candidate.template_key === element.building_template; });
    return Boolean(template) && template.is_free_standing;
  });
  if (isEveryTemplateFreeStanding) {
    // A type with its own shape is turned freely; drag the element in the plan to move it.
    const rotationInput = addPropertyRow(container, 'Rotation °', createSharedNumberInput(
      sharedFieldValue(elements, function readRotation(element) { return element.building_template_rotation_degrees || 0; }), 1
    ));
    rotationInput.min = '-360';
    rotationInput.step = '5';
    rotationInput.title = 'Turns the building counter-clockwise; the yellow arrow in the plan shows its front';
    bindFieldToElements(rotationInput, elements, 'building_template_rotation_degrees', 'number');
  }
  const frontSelect = addPropertyRow(container, 'Template front', createSharedSelect(
    TEMPLATE_FRONT_OPTIONS, sharedFieldValue(elements, function readTurns(element) { return String(element.building_template_quarter_turns || 0); })
  ));
  frontSelect.title = 'The yellow arrow in the plan shows the front of the template';
  bindFieldToElements(frontSelect, elements, 'building_template_quarter_turns', 'number');
  const seedInput = addPropertyRow(container, 'Template variation', createSharedNumberInput(
    sharedFieldValue(elements, function readSeed(element) { return element.building_template_seed || 1; }), 1
  ));
  seedInput.title = 'Another number gives other sign colours and other varied details';
  bindFieldToElements(seedInput, elements, 'building_template_seed', 'number');
  const infoElement = createElement('div', 'muted');
  infoElement.id = 'template-info';
  container.appendChild(infoElement);
  refreshTemplateInfo();
}

function refreshTemplateInfo() {
  // Says at which size the template of the selected building is actually built.
  const state = applicationState;
  const infoElement = document.getElementById('template-info');
  if (!infoElement) {
    return;
  }
  const selectedIds = state.selectedElementIds;
  let solid = null;
  if (selectedIds.length === 1 && state.evaluation) {
    solid = state.evaluation.solids.find(function matchesSelection(candidate) {
      return candidate.id === selectedIds[0] && candidate.origin !== 'existing' && Boolean(candidate.template);
    }) || null;
  }
  if (!solid) {
    infoElement.textContent = selectedIds.length === 1 ? '' : 'Each building gets the template at its own size.';
    return;
  }
  const template = solid.template;
  infoElement.textContent =
    'Template built at ' + template.width_meters + ' × ' + template.depth_meters + ' m, ' + template.floor_count + ' floors ' +
    '(the outline holds a rectangle of ' + template.fitted_width_meters + ' × ' + template.fitted_depth_meters + ' m). ' +
    (template.infill_module_count
      ? template.infill_module_count + ' infill module(s) with ' + template.infill_footprint_area_square_meters +
        ' m² fill the rest of the outline with the same floors and walls. '
      : '') +
    template.notes.join(' ') + ' Dashed rectangle in the plan = template body, yellow arrow = front.';
  if (template.is_outline_following) {
    infoElement.textContent = 'Follows the drawn outline with ' + template.floor_count + ' floors: reshape the outline and the building follows. ' +
      'The yellow arrow in the plan shows the side the front is taken from. ' + template.notes.join(' ');
  }
  if (template.is_free_standing) {
    infoElement.textContent = 'Built ' + template.width_meters + ' m wide with ' + template.floor_count + ' floors, at the centre of the outline. ' +
      'Drag to move, "Rotation" to turn; the yellow arrow in the plan shows the front. ' + template.notes.join(' ');
  }
}

function sharedFieldValue(elements, readValue) {
  // The value all elements have in common, or isMixed when they differ.
  const firstValue = readValue(elements[0]);
  for (const element of elements) {
    if (readValue(element) !== firstValue) {
      return { isMixed: true, value: undefined };
    }
  }
  return { isMixed: false, value: firstValue };
}

function bindFieldToElements(inputElement, elements, fieldName, valueKind) {
  // One change is written to every selected element, as a single undo step.
  inputElement.addEventListener('change', function applyFieldChangeToAll() {
    let newValue = inputElement.value;
    if (newValue === MIXED_OPTION_VALUE) {
      return;
    }
    if (valueKind === 'number') {
      newValue = inputElement.value === '' ? undefined : Number(inputElement.value);
    }
    rememberForUndo();
    for (const element of elements) {
      if (newValue === undefined || newValue === '') {
        delete element[fieldName];
      } else {
        element[fieldName] = newValue;
      }
    }
    markSketchChanged();
    if (fieldName === 'level_key') {
      const selectedIds = elements.map(function getId(element) { return element.id; });
      setActiveLevel(newValue);
      applicationState.selectedElementIds = selectedIds;
    }
    notify('selection-changed');
  });
}

function createSharedSelect(options, sharedValue) {
  const shownOptions = sharedValue.isMixed ? [{ value: MIXED_OPTION_VALUE, label: '(mixed)' }].concat(options) : options;
  return createSelect(shownOptions, sharedValue.isMixed ? MIXED_OPTION_VALUE : sharedValue.value);
}

function createSharedNumberInput(sharedValue, step, placeholder) {
  return createNumberInput(sharedValue.value, step, sharedValue.isMixed ? 'mixed' : placeholder);
}

function buildMultipleSelectionProperties(container, elements) {
  const state = applicationState;
  const elementTypes = elements.map(elementTypeOf);
  function everyType(testType) {
    return elementTypes.every(testType);
  }
  const countByTypeLabel = {};
  for (const elementType of elementTypes) {
    countByTypeLabel[elementType.label] = (countByTypeLabel[elementType.label] || 0) + 1;
  }
  const typeSummary = Object.keys(countByTypeLabel).map(function describeType(typeLabel) {
    return countByTypeLabel[typeLabel] + ' × ' + typeLabel;
  }).join(', ');
  container.appendChild(createElement('div', '', elements.length + ' elements selected'));
  container.appendChild(createElement('div', 'muted', typeSummary + '. A change here is applied to all of them.'));

  const firstGeometry = elementTypes[0].geometry;
  if (everyType(function hasSameGeometry(elementType) { return elementType.geometry === firstGeometry; })) {
    const sameGeometryTypes = state.protocol.element_types.filter(function sameGeometry(candidateType) { return candidateType.geometry === firstGeometry; });
    const typeSelect = addPropertyRow(container, 'Type', createSharedSelect(
      sameGeometryTypes.map(function toOption(candidateType) { return { value: candidateType.key, label: candidateType.label + ' ' + candidateType.label_chinese }; }),
      sharedFieldValue(elements, function readType(element) { return element.element_type; })
    ));
    bindFieldToElements(typeSelect, elements, 'element_type', 'text');
  }
  const sharedName = sharedFieldValue(elements, function readName(element) { return element.name || ''; });
  const nameInput = addPropertyRow(container, 'Name', createTextInput(sharedName.value));
  if (sharedName.isMixed) {
    nameInput.placeholder = 'mixed';
  }
  bindFieldToElements(nameInput, elements, 'name', 'text');

  if (everyType(function hasOwnLevel(elementType) { return !elementType.applies_to_all_levels; })) {
    const levelSelect = addPropertyRow(container, 'Level', createSharedSelect(
      levelsFromTopToBottom().map(function toOption(level) { return { value: level.key, label: level.label }; }),
      sharedFieldValue(elements, function readLevel(element) { return element.level_key; })
    ));
    bindFieldToElements(levelSelect, elements, 'level_key', 'text');
  }
  if (everyType(function hasProgram(elementType) { return Boolean(elementType.has_program); })) {
    const programSelect = addPropertyRow(container, 'Program', createSharedSelect(
      state.protocol.programs.map(function toOption(program) { return { value: program.key, label: program.label + ' ' + program.label_chinese }; }),
      sharedFieldValue(elements, function readProgram(element) { return element.program || elementTypeOf(element).default_program; })
    ));
    bindFieldToElements(programSelect, elements, 'program', 'text');
  }
  if (everyType(function hasFloorCount(elementType) { return Boolean(elementType.has_floor_count); })) {
    bindFieldToElements(
      addPropertyRow(container, 'Floors', createSharedNumberInput(sharedFieldValue(elements, function readFloors(element) { return element.floor_count || 1; }), 1)),
      elements, 'floor_count', 'number'
    );
    bindFieldToElements(
      addPropertyRow(container, 'Floor height m', createSharedNumberInput(
        sharedFieldValue(elements, function readFloorHeight(element) { return element.floor_height_meters; }), 0.1, 'by program'
      )),
      elements, 'floor_height_meters', 'number'
    );
  }
  if (state.buildingTemplates.length && everyType(function isBuilding(elementType) { return elementType.key === 'building'; })) {
    addBuildingTemplateRows(container, elements);
  }
  if (firstGeometry === 'polyline' && everyType(function isPolyline(elementType) { return elementType.geometry === 'polyline'; })) {
    bindFieldToElements(
      addPropertyRow(container, 'Width m', createSharedNumberInput(sharedFieldValue(elements, elementWidthMeters), 0.5)),
      elements, 'width_meters', 'number'
    );
  }
  if (everyType(function hasHeight(elementType) {
    return elementType.geometry !== 'point' && elementType.key !== 'site_boundary' && elementType.key !== 'demolish';
  })) {
    bindFieldToElements(
      addPropertyRow(container, 'Base offset m', createSharedNumberInput(
        sharedFieldValue(elements, function readBaseOffset(element) { return element.base_offset_meters; }), 0.5, 'default'
      )),
      elements, 'base_offset_meters', 'number'
    );
    bindFieldToElements(
      addPropertyRow(container, 'Height m', createSharedNumberInput(
        sharedFieldValue(elements, function readHeight(element) { return element.height_meters; }), 0.5, 'auto'
      )),
      elements, 'height_meters', 'number'
    );
  }

  let totalFootprintArea = 0;
  for (const element of elements) {
    if (elementTypeOf(element).geometry === 'polygon' && element.points.length >= 3) {
      totalFootprintArea += polygonAreaSquareMeters(element.points);
    }
  }
  if (totalFootprintArea > 0) {
    const readout = createElement('div', 'readout');
    readout.appendChild(createElement('div', '', 'Footprint in total  '));
    readout.lastChild.appendChild(createElement('b', '', formatArea(totalFootprintArea)));
    container.appendChild(readout);
  }

  const selectedIds = elements.map(function getId(element) { return element.id; });
  const selectionButtonRow = createElement('div', 'button-row');
  const copyAllButton = createElement('button', '', 'Copy');
  copyAllButton.title = 'Ctrl+C';
  copyAllButton.addEventListener('click', function copySelection() { copySelectionToClipboard(); });
  const duplicateAllButton = createElement('button', '', 'Duplicate');
  duplicateAllButton.title = 'Ctrl+D';
  duplicateAllButton.addEventListener('click', function duplicateSelection() {
    duplicateElements(selectedIds, [15, -15]);
    requestRender();
  });
  const deleteAllButton = createElement('button', '', 'Delete');
  deleteAllButton.title = 'Delete key';
  deleteAllButton.addEventListener('click', function deleteSelection() {
    deleteElements(selectedIds);
    requestRender();
  });
  selectionButtonRow.appendChild(copyAllButton);
  selectionButtonRow.appendChild(duplicateAllButton);
  selectionButtonRow.appendChild(deleteAllButton);
  container.appendChild(selectionButtonRow);
}

function buildReferenceSelectionProperties(container, referenceElements) {
  // Existing elements of the surveyed station, selected under a proposal.
  const referenceIds = referenceElements.map(function getId(element) { return element.id; });
  const demolishedCount = referenceIds.filter(isExistingElementDemolished).length;
  const title = referenceElements.length === 1
    ? 'Existing: ' + (referenceElements[0].name || elementTypeOf(referenceElements[0]).label)
    : referenceElements.length + ' existing elements selected';
  container.appendChild(createElement('div', '', title));
  let statusText = 'Kept in this scheme.';
  if (demolishedCount === referenceElements.length) {
    statusText = 'Marked as demolished: not shown in 3D, not counted, switched off in the USD model.';
  } else if (demolishedCount > 0) {
    statusText = demolishedCount + ' of them marked as demolished.';
  }
  container.appendChild(createElement('div', 'muted', statusText));
  if (referenceElements.length === 1) {
    const element = referenceElements[0];
    const elementType = elementTypeOf(element);
    const readout = createElement('div', 'readout');
    readout.appendChild(createElement('div', '', elementType.label + ' · level ' + (element.level_key || 'all')));
    if (elementType.geometry === 'polygon' && element.points.length >= 3) {
      readout.appendChild(createElement('div', '', 'Footprint  ' + formatArea(polygonAreaSquareMeters(element.points))));
    }
    readout.appendChild(createElement('div', 'muted', 'id ' + element.id));
    container.appendChild(readout);
  }
  const buttonRow = createElement('div', 'button-row');
  if (demolishedCount < referenceElements.length) {
    const demolishButton = createElement('button', '', 'Mark as demolished');
    demolishButton.title = 'Delete key';
    demolishButton.addEventListener('click', function markDemolished() {
      setExistingElementsDemolished(referenceIds, true);
      requestRender();
    });
    buttonRow.appendChild(demolishButton);
  }
  if (demolishedCount > 0) {
    const keepButton = createElement('button', '', 'Keep (undo demolition)');
    keepButton.addEventListener('click', function keepElements() {
      setExistingElementsDemolished(referenceIds, false);
      requestRender();
    });
    buttonRow.appendChild(keepButton);
  }
  if (referenceElements.length === 1) {
    const adoptButton = createElement('button', '', 'Copy into sketch');
    adoptButton.title = 'Alt+click · makes an editable copy in the sketch';
    adoptButton.addEventListener('click', function adoptElement() {
      adoptExistingElement(referenceElements[0]);
      applicationState.selectedReferenceElementIds = [];
      notify('selection-changed');
      requestRender();
    });
    buttonRow.appendChild(adoptButton);
  }
  container.appendChild(buttonRow);
}

function buildContextBuildingSelectionProperties(container, buildings) {
  // City buildings (OSM) around the station, selected in the plan or the 3D view.
  const buildingIds = buildings.map(function getId(building) { return building.osm_id; });
  const demolishedCount = buildingIds.filter(isContextBuildingDemolished).length;
  const title = buildings.length === 1
    ? 'City building: ' + (buildings[0].name_local || buildings[0].name || buildings[0].building_class || 'unnamed')
    : buildings.length + ' city buildings selected';
  container.appendChild(createElement('div', '', title));
  let statusText = 'Kept in this scheme.';
  if (demolishedCount === buildings.length) {
    statusText = 'Marked as demolished: not shown in 3D, switched off in the USD model.';
  } else if (demolishedCount > 0) {
    statusText = demolishedCount + ' of them marked as demolished.';
  }
  container.appendChild(createElement('div', 'muted', statusText));
  const readout = createElement('div', 'readout');
  let totalFootprintArea = 0;
  for (const building of buildings) {
    totalFootprintArea += polygonAreaSquareMeters(building.exterior);
  }
  readout.appendChild(createElement('div', '', (buildings.length === 1 ? 'Footprint  ' : 'Total footprint  ') + formatArea(totalFootprintArea)));
  if (buildings.length === 1) {
    const building = buildings[0];
    if (building.height_meters) {
      readout.appendChild(createElement('div', '', 'Height  ' + formatNumber(building.height_meters, 1) + ' m' + (building.height_is_measured ? '' : ' (estimated)')));
    }
    readout.appendChild(createElement('div', 'muted', 'OpenStreetMap ' + building.osm_id));
  }
  container.appendChild(readout);
  const buttonRow = createElement('div', 'button-row');
  if (demolishedCount < buildings.length) {
    const demolishButton = createElement('button', '', 'Mark as demolished');
    demolishButton.title = 'Delete key';
    demolishButton.addEventListener('click', function markDemolished() {
      setContextBuildingsDemolished(buildingIds, true);
      requestRender();
    });
    buttonRow.appendChild(demolishButton);
  }
  if (demolishedCount > 0) {
    const keepButton = createElement('button', '', 'Keep (undo demolition)');
    keepButton.addEventListener('click', function keepBuildings() {
      setContextBuildingsDemolished(buildingIds, false);
      requestRender();
    });
    buttonRow.appendChild(keepButton);
  }
  container.appendChild(buttonRow);
}

function refreshPropertiesPanel() {
  const state = applicationState;
  const container = document.getElementById('properties-panel');
  const element = selectedElement();
  container.replaceChildren();
  const referenceElements = selectedReferenceElements();
  if (!element && referenceElements.length) {
    container.className = '';
    buildReferenceSelectionProperties(container, referenceElements);
    return;
  }
  const contextBuildings = selectedContextBuildings();
  if (!element && contextBuildings.length) {
    container.className = '';
    buildContextBuildingSelectionProperties(container, contextBuildings);
    return;
  }
  if (!element) {
    container.className = 'muted';
    container.textContent = 'Nothing selected. Pick the Select tool (S) and click an element.';
    const demolishedIds = demolishedExistingElementIds();
    if (demolishedIds.length) {
      const demolitionRow = createElement('div', 'button-row');
      const restoreButton = createElement('button', '', 'Keep all ' + demolishedIds.length + ' demolished existing elements again');
      restoreButton.addEventListener('click', function restoreAll() {
        setExistingElementsDemolished(demolishedIds.slice(), false);
        requestRender();
      });
      demolitionRow.appendChild(restoreButton);
      container.appendChild(demolitionRow);
    }
    const demolishedBuildingIds = demolishedContextBuildingIds();
    if (demolishedBuildingIds.length) {
      const buildingRow = createElement('div', 'button-row');
      const restoreBuildingsButton = createElement('button', '', 'Keep all ' + demolishedBuildingIds.length + ' demolished city buildings again');
      restoreBuildingsButton.addEventListener('click', function restoreAllBuildings() {
        setContextBuildingsDemolished(demolishedBuildingIds.slice(), false);
        requestRender();
      });
      buildingRow.appendChild(restoreBuildingsButton);
      container.appendChild(buildingRow);
    }
    const copiedLabel = clipboardLabel();
    if (copiedLabel) {
      const pasteRow = createElement('div', 'button-row');
      const pasteButton = createElement('button', '', 'Paste ' + copiedLabel + ' on this level');
      pasteButton.title = 'Ctrl+V keeps the plan position · Ctrl+Shift+V pastes at the pointer';
      pasteButton.addEventListener('click', function pasteCopiedElement() { pasteFromClipboard(false); });
      pasteRow.appendChild(pasteButton);
      container.appendChild(pasteRow);
    }
    return;
  }
  container.className = '';
  if (state.selectedElementIds.length > 1) {
    buildMultipleSelectionProperties(container, selectedElements());
    return;
  }
  const elementType = elementTypeOf(element);

  const sameGeometryTypes = state.protocol.element_types.filter(function sameGeometry(candidateType) {
    return candidateType.geometry === elementType.geometry;
  });
  const typeSelect = addPropertyRow(container, 'Type', createSelect(
    sameGeometryTypes.map(function toOption(candidateType) { return { value: candidateType.key, label: candidateType.label + ' ' + candidateType.label_chinese }; }),
    element.element_type
  ));
  bindField(typeSelect, element, 'element_type', 'text');

  const nameInput = addPropertyRow(container, elementType.key === 'note' ? 'Title' : 'Name', createTextInput(element.name));
  nameInput.id = 'property-name-input';
  bindField(nameInput, element, 'name', 'text');

  if (elementType.key === 'note') {
    const textArea = createElement('textarea');
    textArea.value = element.text || '';
    addPropertyRow(container, 'Text', textArea);
    bindField(textArea, element, 'text', 'text');
  }

  if (!elementType.applies_to_all_levels) {
    const levelSelect = addPropertyRow(container, 'Level', createSelect(
      levelsFromTopToBottom().map(function toOption(level) { return { value: level.key, label: level.label }; }),
      element.level_key
    ));
    bindField(levelSelect, element, 'level_key', 'text');
  }
  if (elementType.key === 'demolish') {
    const allLevelsCheckbox = createElement('input');
    allLevelsCheckbox.type = 'checkbox';
    allLevelsCheckbox.checked = Boolean(element.applies_to_all_levels);
    addPropertyRow(container, 'All levels', allLevelsCheckbox);
    bindField(allLevelsCheckbox, element, 'applies_to_all_levels', 'checkbox');
  }
  if (elementType.has_program) {
    const programSelect = addPropertyRow(container, 'Program', createSelect(
      state.protocol.programs.map(function toOption(program) { return { value: program.key, label: program.label + ' ' + program.label_chinese }; }),
      element.program || elementType.default_program
    ));
    bindField(programSelect, element, 'program', 'text');
  }
  const program = state.programsByKey[element.program || elementType.default_program];
  if (elementType.has_floor_count) {
    bindField(addPropertyRow(container, 'Floors', createNumberInput(element.floor_count || 1, 1)), element, 'floor_count', 'number');
    bindField(
      addPropertyRow(container, 'Floor height m', createNumberInput(element.floor_height_meters, 0.1, program ? program.default_floor_height_meters : '')),
      element, 'floor_height_meters', 'number'
    );
  }
  if (elementType.key === 'building' && state.buildingTemplates.length) {
    addBuildingTemplateRows(container, [element]);
  }
  if (elementType.geometry === 'polyline') {
    bindField(addPropertyRow(container, 'Width m', createNumberInput(elementWidthMeters(element), 0.5)), element, 'width_meters', 'number');
  }
  if (elementType.geometry !== 'point' && elementType.key !== 'site_boundary' && elementType.key !== 'demolish') {
    bindField(
      addPropertyRow(container, 'Base offset m', createNumberInput(element.base_offset_meters, 0.5, elementType.default_base_offset_meters || 0)),
      element, 'base_offset_meters', 'number'
    );
    bindField(
      addPropertyRow(container, 'Height m', createNumberInput(element.height_meters, 0.5, 'auto')),
      element, 'height_meters', 'number'
    );
  }
  if (elementType.key === 'vertical_circulation') {
    const connectsInput = createTextInput(element.connects_levels);
    connectsInput.placeholder = 'B1,G,L2';
    bindField(addPropertyRow(container, 'Connects levels', connectsInput), element, 'connects_levels', 'text');
  }
  if (elementType.key !== 'note') {
    const noteArea = createElement('textarea');
    noteArea.value = element.note || '';
    addPropertyRow(container, 'Note', noteArea);
    bindField(noteArea, element, 'note', 'text');
  }

  const readout = createElement('div', 'readout');
  if (elementType.geometry === 'polygon' && element.points.length >= 3) {
    const footprintArea = polygonAreaSquareMeters(element.points);
    readout.appendChild(createElement('div', '', 'Footprint  '));
    readout.lastChild.appendChild(createElement('b', '', formatArea(footprintArea)));
    readout.appendChild(createElement('div', '', 'Perimeter  ' + formatNumber(polylineLengthMeters(element.points, true), 1) + ' m'));
    if (elementType.counts_as_floor_area) {
      const floorCount = elementType.has_floor_count ? Math.max(1, Number(element.floor_count) || 1) : 1;
      const floorHeight = Number(element.floor_height_meters) || (program && elementType.has_floor_count ? program.default_floor_height_meters : null);
      readout.appendChild(createElement('div', '', 'Gross floor area  '));
      readout.lastChild.appendChild(createElement('b', '', formatArea(footprintArea * floorCount)));
      if (elementType.has_floor_count && floorHeight) {
        readout.appendChild(createElement('div', '', 'Height  ' + formatNumber(Number(element.height_meters) || floorCount * floorHeight, 1) + ' m'));
      }
    }
  } else if (elementType.geometry === 'polyline') {
    const centerLineLength = polylineLengthMeters(element.points, false);
    readout.appendChild(createElement('div', '', 'Length  '));
    readout.lastChild.appendChild(createElement('b', '', formatNumber(centerLineLength, 1) + ' m'));
    readout.appendChild(createElement('div', '', 'Area  ' + formatArea(centerLineLength * elementWidthMeters(element))));
  } else {
    readout.appendChild(createElement('div', '', 'Position  ' + element.points[0][0].toFixed(1) + ', ' + element.points[0][1].toFixed(1)));
  }
  readout.appendChild(createElement('div', 'muted', 'id ' + element.id + (element.source ? ' · ' + element.source : '')));
  container.appendChild(readout);

  const buttonRow = createElement('div', 'button-row');
  const duplicateButton = createElement('button', '', 'Duplicate');
  duplicateButton.title = 'Ctrl+D';
  duplicateButton.addEventListener('click', function duplicateSelected() {
    duplicateElement(element.id, [15, -15]);
    requestRender();
  });
  const deleteButton = createElement('button', '', 'Delete');
  deleteButton.title = 'Delete key';
  deleteButton.addEventListener('click', function deleteSelected() {
    deleteElement(element.id);
    requestRender();
  });
  const copyButton = createElement('button', '', 'Copy');
  copyButton.title = 'Ctrl+C · then switch level or sketch and paste with Ctrl+V';
  copyButton.addEventListener('click', function copySelected() { copySelectionToClipboard(); });
  buttonRow.appendChild(copyButton);
  buttonRow.appendChild(duplicateButton);
  buttonRow.appendChild(deleteButton);
  container.appendChild(buttonRow);
}

function refreshElementTypeSwitches() {
  // Shows the per-type visibility and lock state, e.g. after a sketch brought its own layer settings.
  const state = applicationState;
  for (const toolRow of document.querySelectorAll('#element-tools .tool-row')) {
    const elementTypeKey = toolRow.querySelector('.tool-button').dataset.toolKey;
    toolRow.querySelector('.element-type-visibility').checked = !state.hiddenElementTypes[elementTypeKey];
    toolRow.querySelector('.element-type-lock').classList.toggle('active', Boolean(state.lockedElementTypes[elementTypeKey]));
  }
}

// ---- layers and comparison ---------------------------------------------------------------

function buildLayersPanel() {
  const state = applicationState;
  const container = document.getElementById('layers-panel');
  container.replaceChildren();
  for (const layerSwitch of LAYER_SWITCHES) {
    const row = createElement('div', 'layer-row');
    const visibilityLabel = createElement('label', 'layer-visibility');
    const checkbox = createElement('input');
    checkbox.type = 'checkbox';
    checkbox.title = 'Show / hide';
    checkbox.checked = state.visibility[layerSwitch.key];
    checkbox.addEventListener('change', function toggleLayer() {
      state.visibility[layerSwitch.key] = checkbox.checked;
      notify('layers-changed');
    });
    visibilityLabel.appendChild(checkbox);
    visibilityLabel.appendChild(createElement('span', '', layerSwitch.label));
    row.appendChild(visibilityLabel);
    if (layerSwitch.canBeLocked) {
      const lockButton = createElement('button', 'layer-lock');
      function refreshLockButton() {
        const isLocked = state.locks[layerSwitch.key];
        lockButton.textContent = isLocked ? 'locked' : 'lock';
        lockButton.classList.toggle('active', isLocked);
        lockButton.title = isLocked
          ? 'Locked: elements of this layer cannot be selected, changed or copied. Click to unlock.'
          : 'Click to lock this layer against selecting and editing.';
      }
      lockButton.addEventListener('click', function toggleLock() {
        state.locks[layerSwitch.key] = !state.locks[layerSwitch.key];
        refreshLockButton();
        notify('layers-changed');
      });
      refreshLockButton();
      row.appendChild(lockButton);
    }
    container.appendChild(row);
  }
  function addOpacitySlider(label, opacityStateName) {
    const opacityRow = createElement('label', 'layer-row');
    opacityRow.appendChild(createElement('span', 'muted', label));
    const opacitySlider = createElement('input');
    opacitySlider.type = 'range';
    opacitySlider.min = '0.05';
    opacitySlider.max = '1';
    opacitySlider.step = '0.05';
    opacitySlider.value = String(state[opacityStateName]);
    opacitySlider.addEventListener('input', function changeOpacity() {
      state[opacityStateName] = Number(opacitySlider.value);
      notify('layers-changed');
    });
    opacityRow.appendChild(opacitySlider);
    container.appendChild(opacityRow);
  }
  addOpacitySlider('Photo strength', 'aerialOpacity');
  addOpacitySlider('Other levels strength', 'otherLevelsOpacity');
}

async function loadComparisonSite(siteKey) {
  const comparison = applicationState.comparison;
  comparison.siteKey = siteKey;
  comparison.layers = null;
  if (siteKey) {
    const response = await fetch(projectFileUrl('data/sites/' + siteKey + '.json'));
    if (response.ok) {
      comparison.layers = (await response.json()).layers;
    }
  }
  notify('comparison-changed');
}

function buildComparisonPanel() {
  const state = applicationState;
  const comparison = state.comparison;
  const container = document.getElementById('comparison-panel');
  container.replaceChildren();
  const siteOptions = [{ value: '', label: '— none —' }];
  for (const siteKey of Object.keys(state.allSites)) {
    if (siteKey !== state.project.site_key) {
      siteOptions.push({ value: siteKey, label: state.allSites[siteKey].display_name });
    }
  }
  const siteSelect = createSelect(siteOptions, comparison.siteKey);
  siteSelect.addEventListener('change', function chooseSite() { loadComparisonSite(siteSelect.value); });
  addPropertyRow(container, 'Overlay station', siteSelect);

  const rotationSlider = createElement('input');
  rotationSlider.type = 'range';
  rotationSlider.min = '-180';
  rotationSlider.max = '180';
  rotationSlider.step = '1';
  rotationSlider.value = String(comparison.rotationDegrees);
  rotationSlider.addEventListener('input', function rotateOverlay() {
    comparison.rotationDegrees = Number(rotationSlider.value);
    notify('comparison-changed');
  });
  addPropertyRow(container, 'Rotate', rotationSlider);

  const buttonRow = createElement('div', 'button-row');
  const moveButton = createElement('button', '', 'Move overlay');
  moveButton.title = 'While active, dragging on the plan moves the overlay station';
  moveButton.addEventListener('click', function toggleMoving() {
    comparison.isMoving = !comparison.isMoving;
    moveButton.classList.toggle('active', comparison.isMoving);
  });
  const centerButton = createElement('button', '', 'Re-centre');
  centerButton.addEventListener('click', function recenterOverlay() {
    comparison.offsetX = 0;
    comparison.offsetY = 0;
    comparison.rotationDegrees = 0;
    rotationSlider.value = '0';
    notify('comparison-changed');
  });
  buttonRow.appendChild(moveButton);
  buttonRow.appendChild(centerButton);
  container.appendChild(buttonRow);
  container.appendChild(createElement(
    'div', 'muted',
    'Same scale as the drawing. Cyan = buildings, magenta = station building, orange = platforms, yellow = tracks.'
  ));
}

// ---- technical specifications --------------------------------------------------------------

function addSpecificationRow(table, title, value) {
  const row = createElement('tr');
  row.appendChild(createElement('td', '', title));
  row.appendChild(createElement('td', '', value));
  table.appendChild(row);
}

function refreshSpecificationsPanel() {
  const state = applicationState;
  const container = document.getElementById('specs-panel');
  const readingPanel = document.getElementById('reading-panel');
  const evaluation = state.evaluation;
  container.replaceChildren();
  if (!evaluation) {
    container.className = 'muted';
    container.textContent = '–';
    return;
  }
  container.className = '';
  const summary = evaluation.specifications.summary;
  const resulting = evaluation.specifications.resulting_scheme;
  const surveyed = evaluation.specifications.existing_as_surveyed;
  const newQuantities = evaluation.specifications.new;

  const summaryTable = createElement('table', 'specs');
  addSpecificationRow(summaryTable, 'Site area', formatArea(summary.site_area_square_meters));
  addSpecificationRow(summaryTable, 'GFA resulting', formatNumber(summary.gross_floor_area_square_meters) + ' m²');
  addSpecificationRow(summaryTable, '– above / below ground', formatNumber(summary.above_ground_floor_area_square_meters) + ' / ' + formatNumber(summary.below_ground_floor_area_square_meters));
  addSpecificationRow(summaryTable, 'Floor area ratio', summary.floor_area_ratio === null ? '–' : formatNumber(summary.floor_area_ratio, 2));
  addSpecificationRow(summaryTable, 'Coverage', summary.building_coverage_ratio === null ? '–' : formatNumber(summary.building_coverage_ratio * 100, 1) + ' %');
  addSpecificationRow(summaryTable, 'New GFA', formatNumber(summary.new_floor_area_square_meters) + ' m²');
  addSpecificationRow(summaryTable, 'Removed GFA', formatNumber(summary.removed_floor_area_square_meters) + ' m²');
  addSpecificationRow(summaryTable, 'Existing removed / cut', summary.removed_element_count + ' / ' + summary.trimmed_element_count);
  container.appendChild(summaryTable);

  container.appendChild(createElement('h3', '', 'Program — resulting GFA vs target (m²)'));
  const programTargets = evaluation.program_targets || {};
  for (const program of state.protocol.programs) {
    const drawnArea = resulting.gross_floor_area_by_program[program.key] || 0;
    const targetArea = programTargets[program.key] || 0;
    if (!drawnArea && !targetArea) {
      continue;
    }
    const programTable = createElement('table', 'specs');
    addSpecificationRow(programTable, program.label, formatNumber(drawnArea) + (targetArea ? ' / ' + formatNumber(targetArea) : ''));
    container.appendChild(programTable);
    const bar = createElement('div', 'program-bar');
    const barFill = createElement('div');
    barFill.style.background = program.color;
    barFill.style.width = (targetArea ? Math.min(100, drawnArea / targetArea * 100) : 100) + '%';
    bar.appendChild(barFill);
    container.appendChild(bar);
  }

  container.appendChild(createElement('h3', '', 'Station and access (existing → resulting)'));
  const quantityTable = createElement('table', 'specs');
  const hasExistingReference = Boolean(state.existingSketch);
  function describeChange(quantityKey, unit, fractionDigits) {
    const resultingValue = formatNumber(resulting[quantityKey], fractionDigits) + unit;
    if (!hasExistingReference) {
      return resultingValue;
    }
    return formatNumber(surveyed[quantityKey], fractionDigits) + ' → ' + resultingValue;
  }
  addSpecificationRow(quantityTable, 'Platforms', describeChange('platform_count', ''));
  addSpecificationRow(quantityTable, 'Platform length', describeChange('platform_total_length_meters', ' m'));
  addSpecificationRow(quantityTable, 'Track length', describeChange('track_total_length_meters', ' m'));
  addSpecificationRow(quantityTable, 'Driveway length', describeChange('driveway_total_length_meters', ' m'));
  addSpecificationRow(quantityTable, 'Drop-off kerb', describeChange('dropoff_kerb_length_meters', ' m'));
  addSpecificationRow(quantityTable, 'Passages', describeChange('passage_total_length_meters', ' m'));
  addSpecificationRow(quantityTable, 'Car spaces (est.)', describeChange('estimated_car_spaces', ''));
  addSpecificationRow(quantityTable, 'Plaza + green', describeChange('open_space_area_square_meters', ' m²'));
  addSpecificationRow(quantityTable, 'Entrances', describeChange('entrance_count', ''));
  addSpecificationRow(quantityTable, 'Highest roof', describeChange('tallest_top_elevation_meters', ' m', 1));
  container.appendChild(quantityTable);
  if (newQuantities.element_count_by_type) {
    const drawnCounts = Object.keys(newQuantities.element_count_by_type).map(function describeCount(typeKey) {
      return newQuantities.element_count_by_type[typeKey] + ' ' + typeKey;
    });
    if (drawnCounts.length) {
      container.appendChild(createElement('div', 'muted', 'New: ' + drawnCounts.join(', ')));
    }
  }
  readingPanel.textContent = evaluation.description || '–';
}

export function initializePanels() {
  buildToolPalette();
  buildLayersPanel();
  buildComparisonPanel();
  refreshToolPalette();
  refreshLevelSwitcher();
  refreshPropertiesPanel();
  subscribe('tool-changed', refreshToolPalette);
  subscribe('level-changed', refreshLevelSwitcher);
  subscribe('sketch-changed', refreshLevelSwitcher);
  subscribe('sketch-loaded', function refreshAfterLoad() {
    buildLayersPanel();
    refreshElementTypeSwitches();
    refreshLevelSwitcher();
    refreshPropertiesPanel();
  });
  subscribe('selection-changed', refreshPropertiesPanel);
  subscribe('clipboard-changed', refreshPropertiesPanel);
  subscribe('evaluation-changed', refreshTemplateInfo);
  subscribe('evaluation-changed', refreshSpecificationsPanel);
  subscribe('focus-name-field', function focusNameField() {
    const nameInput = document.getElementById('property-name-input');
    if (nameInput) {
      nameInput.focus();
    }
  });
}
