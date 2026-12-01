// Shared application state, change notification, sketch editing and plan geometry helpers.

export const applicationState = {
  project: null,
  projectList: [],
  // Building template types that can stand for a drawn building (from /api/templates).
  buildingTemplates: [],
  protocol: null,
  elementTypesByKey: {},
  programsByKey: {},
  siteConfig: null,
  siteLayers: null,
  // Existing buildings with a detailed model (data/landmarks/landmarks.json of the project); empty when there are none.
  landmarks: [],
  // 3D model of the existing roads (data/roads/roads.json of the project); null when the project has none.
  roadModel: null,
  aerialImage: null,
  aerialExtent: null,
  sketch: null,
  existingSketch: null,
  sketchList: [],
  activeLevelKey: 'G',
  activeToolKey: 'select',
  shapeMode: 'polygon',
  // All selected elements; the last one is the primary element (properties panel, reshape handles).
  selectedElementIds: [],
  // Selected elements of the surveyed station shown under a proposal (to mark them as demolished or copy them).
  selectedReferenceElementIds: [],
  // City buildings (OSM) selected in the plan or the 3D view, by OSM id.
  selectedContextBuildingIds: [],
  get selectedElementId() {
    return this.selectedElementIds.length ? this.selectedElementIds[this.selectedElementIds.length - 1] : null;
  },
  set selectedElementId(elementId) {
    this.selectedElementIds = elementId ? [elementId] : [];
  },
  selectedVertexIndex: null,
  draftPoints: [],
  pointerWorldPosition: null,
  view: { centerX: 0, centerY: 0, pixelsPerMeter: 0.8, rotationRadians: 0 },
  isTrackAligned: false,
  visibility: {
    aerial: true,
    sketch: true,
    existingStation: true,
    existingRail: true,
    contextBuildings: true,
    contextRoads: false,
    metro: true,
    otherLevels: true,
    labels: true,
    grid: true,
  },
  locks: {
    sketch: false,
    existingStation: false,
    existingRail: false,
  },
  // Drawn elements of the open sketch can also be hidden or locked per element type.
  hiddenElementTypes: {},
  lockedElementTypes: {},
  aerialOpacity: 0.75,
  // Drawings of the levels other than the active one are shown faded, under the active level.
  otherLevelsOpacity: 0.3,
  // Copied element waiting to be pasted: { element, pasteCountByPlace }.
  clipboard: null,
  comparison: { siteKey: '', layers: null, offsetX: 0, offsetY: 0, rotationDegrees: 0, isMoving: false },
  undoStack: [],
  redoStack: [],
  hasUnsavedChanges: false,
  evaluation: null,
  viewMode: 'plan',
};

const UNDO_STACK_LIMIT = 200;
const listenersByEventName = {};

export function subscribe(eventName, listener) {
  if (!listenersByEventName[eventName]) {
    listenersByEventName[eventName] = [];
  }
  listenersByEventName[eventName].push(listener);
}

export function notify(eventName, detail) {
  const listeners = listenersByEventName[eventName] || [];
  for (const listener of listeners) {
    listener(detail);
  }
}

// ---- project addresses ------------------------------------------------------------

export function projectApiUrl(routePath) {
  return '/api/projects/' + applicationState.project.project_key + '/' + routePath;
}

export function projectFileUrl(relativeFilePath) {
  return applicationState.project.base_url + '/' + relativeFilePath;
}

// ---- drawing layers ---------------------------------------------------------------
// Every element belongs to one drawing layer that can be hidden or locked:
//   'sketch'           what is drawn in a proposal sketch
//   'existingRail'     platforms and tracks of the surveyed station
//   'existingStation'  everything else of the surveyed station
// While the survey itself is open for editing, its elements stay in the two existing layers.

const EXISTING_RAIL_ELEMENT_TYPE_KEYS = ['platform', 'track'];

export function elementLayerKey(element, isReferenceElement) {
  const state = applicationState;
  const belongsToSurvey = isReferenceElement || (state.sketch && state.sketch.sketch_role === 'existing_survey');
  if (!belongsToSurvey) {
    return 'sketch';
  }
  return EXISTING_RAIL_ELEMENT_TYPE_KEYS.indexOf(element.element_type) >= 0 ? 'existingRail' : 'existingStation';
}

export function isElementLayerVisible(element, isReferenceElement) {
  const state = applicationState;
  if (!isReferenceElement && state.hiddenElementTypes[element.element_type]) {
    return false;
  }
  return Boolean(state.visibility[elementLayerKey(element, isReferenceElement)]);
}

export function isElementLayerLocked(element, isReferenceElement) {
  const state = applicationState;
  if (!isReferenceElement && state.lockedElementTypes[element.element_type]) {
    return true;
  }
  return Boolean(state.locks[elementLayerKey(element, isReferenceElement)]);
}

// The layer settings travel with the sketch file (key "layer_settings").

export function collectLayerSettings() {
  const state = applicationState;
  return JSON.parse(JSON.stringify({
    visibility: state.visibility,
    locks: state.locks,
    hidden_element_types: state.hiddenElementTypes,
    locked_element_types: state.lockedElementTypes,
    aerial_opacity: state.aerialOpacity,
    other_levels_opacity: state.otherLevelsOpacity,
  }));
}

export function applyLayerSettings(layerSettings) {
  // Settings missing in an older sketch file keep their current value.
  const state = applicationState;
  if (!layerSettings) {
    return;
  }
  for (const layerKey of Object.keys(state.visibility)) {
    if (layerSettings.visibility && typeof layerSettings.visibility[layerKey] === 'boolean') {
      state.visibility[layerKey] = layerSettings.visibility[layerKey];
    }
  }
  for (const layerKey of Object.keys(state.locks)) {
    if (layerSettings.locks && typeof layerSettings.locks[layerKey] === 'boolean') {
      state.locks[layerKey] = layerSettings.locks[layerKey];
    }
  }
  state.hiddenElementTypes = Object.assign({}, layerSettings.hidden_element_types || {});
  state.lockedElementTypes = Object.assign({}, layerSettings.locked_element_types || {});
  if (typeof layerSettings.aerial_opacity === 'number') {
    state.aerialOpacity = layerSettings.aerial_opacity;
  }
  if (typeof layerSettings.other_levels_opacity === 'number') {
    state.otherLevelsOpacity = layerSettings.other_levels_opacity;
  }
}

// ---- sketch access ----------------------------------------------------------------

export function sketchLevels() {
  const state = applicationState;
  if (state.sketch && state.sketch.levels && state.sketch.levels.length) {
    return state.sketch.levels;
  }
  return state.protocol.default_levels;
}

export function levelsFromTopToBottom() {
  return sketchLevels().slice().sort(function compareElevation(firstLevel, secondLevel) {
    return secondLevel.elevation_meters - firstLevel.elevation_meters;
  });
}

export function levelByKey(levelKey) {
  return sketchLevels().find(function matchesKey(level) { return level.key === levelKey; }) || null;
}

export function elementTypeOf(element) {
  return applicationState.elementTypesByKey[element.element_type] || null;
}

export function elementAppliesToAllLevels(element) {
  const elementType = elementTypeOf(element);
  if (element.applies_to_all_levels !== undefined) {
    return Boolean(element.applies_to_all_levels);
  }
  return Boolean(elementType && elementType.applies_to_all_levels);
}

export function isElementOnLevel(element, levelKey) {
  return elementAppliesToAllLevels(element) || element.level_key === levelKey;
}

export function findElement(elementId) {
  if (!applicationState.sketch) {
    return null;
  }
  return applicationState.sketch.elements.find(function matchesId(element) { return element.id === elementId; }) || null;
}

export function selectedElement() {
  return applicationState.selectedElementId ? findElement(applicationState.selectedElementId) : null;
}

export function selectedElements() {
  const elements = [];
  for (const elementId of applicationState.selectedElementIds) {
    const element = findElement(elementId);
    if (element) {
      elements.push(element);
    }
  }
  return elements;
}

// ---- existing elements under a proposal: selection and demolition marks -----------

export function findReferenceElement(elementId) {
  const existingSketch = applicationState.existingSketch;
  if (!existingSketch) {
    return null;
  }
  return existingSketch.elements.find(function matchesId(element) { return element.id === elementId; }) || null;
}

export function selectedReferenceElements() {
  const elements = [];
  for (const elementId of applicationState.selectedReferenceElementIds) {
    const element = findReferenceElement(elementId);
    if (element) {
      elements.push(element);
    }
  }
  return elements;
}

export function demolishedExistingElementIds() {
  const sketch = applicationState.sketch;
  return (sketch && sketch.demolished_existing_element_ids) || [];
}

export function isExistingElementDemolished(elementId) {
  return demolishedExistingElementIds().indexOf(elementId) >= 0;
}

export function setExistingElementsDemolished(elementIds, isDemolished) {
  // The proposal lists the existing elements it removes; the survey itself is not changed.
  const state = applicationState;
  if (!state.sketch || !elementIds.length) {
    return;
  }
  rememberForUndo();
  let demolishedIds = demolishedExistingElementIds().filter(function isOtherElement(elementId) { return elementIds.indexOf(elementId) < 0; });
  if (isDemolished) {
    demolishedIds = demolishedIds.concat(elementIds);
  }
  state.sketch.demolished_existing_element_ids = demolishedIds;
  markSketchChanged();
  notify('selection-changed');
}

// ---- city buildings (OSM) around the station: selection and demolition marks --------

export function selectableContextBuildings() {
  const siteLayers = applicationState.siteLayers;
  if (!siteLayers) {
    return [];
  }
  return siteLayers.layers.buildings.filter(function isCityBuilding(building) {
    return !building.is_station_building && !building.is_building_part;
  });
}

export function findContextBuilding(buildingId) {
  return selectableContextBuildings().find(function matchesId(building) { return building.osm_id === buildingId; }) || null;
}

export function selectedContextBuildings() {
  const buildings = [];
  for (const buildingId of applicationState.selectedContextBuildingIds) {
    const building = findContextBuilding(buildingId);
    if (building) {
      buildings.push(building);
    }
  }
  return buildings;
}

export function demolishedContextBuildingIds() {
  const sketch = applicationState.sketch;
  return (sketch && sketch.demolished_context_building_ids) || [];
}

export function isContextBuildingDemolished(buildingId) {
  return demolishedContextBuildingIds().indexOf(buildingId) >= 0;
}

export function setContextBuildingsDemolished(buildingIds, isDemolished) {
  // The sketch lists the city buildings it removes; the map data itself is not changed.
  const state = applicationState;
  if (!state.sketch || !buildingIds.length) {
    return;
  }
  rememberForUndo();
  let demolishedIds = demolishedContextBuildingIds().filter(function isOtherBuilding(buildingId) { return buildingIds.indexOf(buildingId) < 0; });
  if (isDemolished) {
    demolishedIds = demolishedIds.concat(buildingIds);
  }
  state.sketch.demolished_context_building_ids = demolishedIds;
  markSketchChanged();
  notify('selection-changed');
}

// ---- template objects: buildings with a shape of their own, placed and turned as a whole ----

const PLACED_OBJECT_OUTLINE_POINT_COUNT = 48;

export function placeTemplateObject(template) {
  // Puts a free-standing template (e.g. the round arena) into the sketch at the middle of the view, on the active level.
  const state = applicationState;
  if (!state.sketch || !state.elementTypesByKey.building) {
    return null;
  }
  const radius = Math.min(template.default_size[0], template.default_size[1]) / 2;
  const points = [];
  for (let pointIndex = 0; pointIndex < PLACED_OBJECT_OUTLINE_POINT_COUNT; pointIndex += 1) {
    const angle = 2 * Math.PI * pointIndex / PLACED_OBJECT_OUTLINE_POINT_COUNT;
    points.push([state.view.centerX + radius * Math.cos(angle), state.view.centerY + radius * Math.sin(angle)]);
  }
  addElement('building', points);
  const element = selectedElement();
  element.name = template.display_name;
  element.building_template = template.template_key;
  element.building_template_rotation_degrees = 0;
  element.floor_count = template.default_size[2];
  if (state.programsByKey.culture) {
    element.program = 'culture';
  }
  markSketchChanged();
  notify('selection-changed');
  return element;
}

export function elementColor(element) {
  const elementType = elementTypeOf(element);
  if (!elementType) {
    return '#888888';
  }
  if (elementType.color_by_program) {
    const program = applicationState.programsByKey[element.program || elementType.default_program];
    if (program) {
      return program.color;
    }
  }
  return elementType.color;
}

export function elementWidthMeters(element) {
  const elementType = elementTypeOf(element);
  return Number(element.width_meters) || (elementType && elementType.default_width_meters) || 1;
}

// ---- editing with undo ------------------------------------------------------------

function serializeUndoSnapshot() {
  const sketch = applicationState.sketch;
  return JSON.stringify({
    elements: sketch.elements,
    demolished_existing_element_ids: sketch.demolished_existing_element_ids || [],
    demolished_context_building_ids: sketch.demolished_context_building_ids || [],
  });
}

export function rememberForUndo() {
  const state = applicationState;
  state.undoStack.push(serializeUndoSnapshot());
  if (state.undoStack.length > UNDO_STACK_LIMIT) {
    state.undoStack.shift();
  }
  state.redoStack.length = 0;
}

export function markSketchChanged() {
  applicationState.hasUnsavedChanges = true;
  notify('sketch-changed');
}

function restoreElements(serializedElements, stackToPushCurrent) {
  const state = applicationState;
  stackToPushCurrent.push(serializeUndoSnapshot());
  const snapshot = JSON.parse(serializedElements);
  state.sketch.elements = snapshot.elements;
  state.sketch.demolished_existing_element_ids = snapshot.demolished_existing_element_ids;
  state.sketch.demolished_context_building_ids = snapshot.demolished_context_building_ids || [];
  state.selectedElementIds = state.selectedElementIds.filter(function stillExists(elementId) {
    return Boolean(findElement(elementId));
  });
  state.selectedVertexIndex = null;
  markSketchChanged();
  notify('selection-changed');
}

export function undo() {
  const state = applicationState;
  if (state.undoStack.length) {
    restoreElements(state.undoStack.pop(), state.redoStack);
  }
}

export function redo() {
  const state = applicationState;
  if (state.redoStack.length) {
    restoreElements(state.redoStack.pop(), state.undoStack);
  }
}

export function createElementIdentifier(elementTypeKey) {
  const existingIdentifiers = new Set(applicationState.sketch.elements.map(function getId(element) { return element.id; }));
  let sequenceNumber = applicationState.sketch.elements.length + 1;
  let candidateIdentifier = elementTypeKey + '_' + String(sequenceNumber).padStart(3, '0');
  while (existingIdentifiers.has(candidateIdentifier)) {
    sequenceNumber += 1;
    candidateIdentifier = elementTypeKey + '_' + String(sequenceNumber).padStart(3, '0');
  }
  return candidateIdentifier;
}

export function addElement(elementTypeKey, points) {
  const state = applicationState;
  const elementType = state.elementTypesByKey[elementTypeKey];
  rememberForUndo();
  const element = {
    id: createElementIdentifier(elementTypeKey),
    element_type: elementTypeKey,
    level_key: state.activeLevelKey,
    name: '',
    points: points.map(function roundPoint(point) { return [roundToCentimeter(point[0]), roundToCentimeter(point[1])]; }),
  };
  if (elementType.has_program) {
    element.program = elementType.default_program;
  }
  if (elementType.has_floor_count) {
    element.floor_count = 1;
  }
  if (elementType.geometry === 'polyline') {
    element.width_meters = elementType.default_width_meters;
  }
  if (elementType.applies_to_all_levels) {
    element.applies_to_all_levels = true;
  }
  if (state.sketch.sketch_role === 'existing_survey') {
    element.status = 'existing';
    element.source = 'hand sketch';
  }
  state.sketch.elements.push(element);
  state.selectedElementId = element.id;
  state.selectedVertexIndex = null;
  markSketchChanged();
  notify('selection-changed');
  return element;
}

export function deleteElement(elementId) {
  const state = applicationState;
  rememberForUndo();
  state.sketch.elements = state.sketch.elements.filter(function keepOthers(element) { return element.id !== elementId; });
  state.selectedElementIds = state.selectedElementIds.filter(function isOtherElement(selectedId) {
    return selectedId !== elementId;
  });
  state.selectedVertexIndex = null;
  markSketchChanged();
  notify('selection-changed');
}

export function duplicateElement(elementId, offsetMeters) {
  const state = applicationState;
  const sourceElement = findElement(elementId);
  if (!sourceElement) {
    return null;
  }
  rememberForUndo();
  const copiedElement = JSON.parse(JSON.stringify(sourceElement));
  copiedElement.id = createElementIdentifier(sourceElement.element_type);
  copiedElement.points = copiedElement.points.map(function shiftPoint(point) {
    return [point[0] + offsetMeters[0], point[1] + offsetMeters[1]];
  });
  state.sketch.elements.push(copiedElement);
  state.selectedElementId = copiedElement.id;
  state.selectedVertexIndex = null;
  markSketchChanged();
  notify('selection-changed');
  return copiedElement;
}

export function deleteElements(elementIds) {
  const state = applicationState;
  if (!elementIds.length) {
    return;
  }
  rememberForUndo();
  state.sketch.elements = state.sketch.elements.filter(function keepOthers(element) { return elementIds.indexOf(element.id) < 0; });
  state.selectedElementIds = state.selectedElementIds.filter(function isKept(selectedId) { return elementIds.indexOf(selectedId) < 0; });
  state.selectedVertexIndex = null;
  markSketchChanged();
  notify('selection-changed');
}

export function duplicateElements(elementIds, offsetMeters) {
  const state = applicationState;
  const sourceElements = elementIds.map(findElement).filter(Boolean);
  if (!sourceElements.length) {
    return [];
  }
  rememberForUndo();
  const copiedElements = [];
  for (const sourceElement of sourceElements) {
    const copiedElement = JSON.parse(JSON.stringify(sourceElement));
    copiedElement.id = createElementIdentifier(sourceElement.element_type);
    copiedElement.points = copiedElement.points.map(function shiftPoint(point) {
      return [point[0] + offsetMeters[0], point[1] + offsetMeters[1]];
    });
    state.sketch.elements.push(copiedElement);
    copiedElements.push(copiedElement);
  }
  state.selectedElementIds = copiedElements.map(function getId(element) { return element.id; });
  state.selectedVertexIndex = null;
  markSketchChanged();
  notify('selection-changed');
  return copiedElements;
}

// ---- copy and paste ---------------------------------------------------------------
// The copied element is also kept in the browser storage, so that it can be pasted
// into another sketch or after the page was reloaded.

const CLIPBOARD_STORAGE_KEY = 'station_app_element_clipboard';

function storeClipboard() {
  try {
    window.localStorage.setItem(CLIPBOARD_STORAGE_KEY, JSON.stringify(applicationState.clipboard));
  } catch (storageError) {
    // The clipboard still works within this page.
  }
}

export function restoreClipboard() {
  try {
    const storedClipboard = JSON.parse(window.localStorage.getItem(CLIPBOARD_STORAGE_KEY));
    if (storedClipboard && storedClipboard.element && !storedClipboard.elements) {
      storedClipboard.elements = [storedClipboard.element];
      delete storedClipboard.element;
    }
    if (storedClipboard && Array.isArray(storedClipboard.elements) && storedClipboard.elements.length) {
      applicationState.clipboard = storedClipboard;
    }
  } catch (storageError) {
    applicationState.clipboard = null;
  }
}

function clipboardPlaceKey(element) {
  // One place = one level of one sketch. Pasting twice into the same place shifts the copy.
  const state = applicationState;
  const levelPart = elementAppliesToAllLevels(element) ? 'all levels' : element.level_key;
  return state.project.project_key + '/' + (state.sketch.sketch_name || '') + '/' + levelPart;
}

export function copyElementsToClipboard(elements, areReferenceElements) {
  const clipboard = { elements: JSON.parse(JSON.stringify(elements)), pasteCountByPlace: {} };
  if (!areReferenceElements) {
    // The originals occupy their own place, so the first paste there is shifted.
    for (const element of elements) {
      clipboard.pasteCountByPlace[clipboardPlaceKey(element)] = 1;
    }
  }
  applicationState.clipboard = clipboard;
  storeClipboard();
  notify('clipboard-changed');
}

export function pasteableClipboardElements() {
  // The copied elements whose type exists in the drawing protocol of this project.
  const clipboard = applicationState.clipboard;
  if (!clipboard) {
    return [];
  }
  return clipboard.elements.filter(function hasKnownType(element) {
    return Boolean(applicationState.elementTypesByKey[element.element_type]);
  });
}

export function clipboardLabel() {
  const elements = pasteableClipboardElements();
  if (!elements.length) {
    return null;
  }
  if (elements.length === 1) {
    return elements[0].name || applicationState.elementTypesByKey[elements[0].element_type].label;
  }
  return elements.length + ' elements';
}

export function pasteClipboardElements(targetCenterPoint, repeatedPasteOffsetMeters) {
  // Pastes onto the active level of the open sketch. With targetCenterPoint the copies are
  // centred there; without it they keep their plan position (shifted when that place
  // already holds the originals or an earlier paste).
  const state = applicationState;
  const clipboard = state.clipboard;
  const sourceElements = pasteableClipboardElements();
  if (!state.sketch || !sourceElements.length) {
    return [];
  }
  rememberForUndo();
  const pastedElements = JSON.parse(JSON.stringify(sourceElements));
  for (const pastedElement of pastedElements) {
    if (!elementAppliesToAllLevels(pastedElement)) {
      pastedElement.level_key = state.activeLevelKey;
    }
  }
  let shiftX = 0;
  let shiftY = 0;
  if (targetCenterPoint) {
    let allPoints = [];
    for (const pastedElement of pastedElements) {
      allPoints = allPoints.concat(pastedElement.points);
    }
    const sourceCenterPoint = polygonCentroid(allPoints);
    shiftX = targetCenterPoint[0] - sourceCenterPoint[0];
    shiftY = targetCenterPoint[1] - sourceCenterPoint[1];
  } else {
    let earlierPasteCount = 0;
    for (const pastedElement of pastedElements) {
      earlierPasteCount = Math.max(earlierPasteCount, clipboard.pasteCountByPlace[clipboardPlaceKey(pastedElement)] || 0);
    }
    shiftX = repeatedPasteOffsetMeters[0] * earlierPasteCount;
    shiftY = repeatedPasteOffsetMeters[1] * earlierPasteCount;
    for (const pastedElement of pastedElements) {
      clipboard.pasteCountByPlace[clipboardPlaceKey(pastedElement)] = earlierPasteCount + 1;
    }
    storeClipboard();
  }
  for (const pastedElement of pastedElements) {
    pastedElement.id = createElementIdentifier(pastedElement.element_type);
    pastedElement.points = pastedElement.points.map(function shiftPoint(point) {
      return [roundToCentimeter(point[0] + shiftX), roundToCentimeter(point[1] + shiftY)];
    });
    if (state.sketch.sketch_role === 'existing_survey') {
      pastedElement.status = 'existing';
    } else {
      delete pastedElement.status;
    }
    state.sketch.elements.push(pastedElement);
  }
  state.selectedElementIds = pastedElements.map(function getId(element) { return element.id; });
  state.selectedVertexIndex = null;
  markSketchChanged();
  notify('selection-changed');
  return pastedElements;
}

export function adoptExistingElement(existingElement) {
  // Copy a surveyed element into the proposal so that it can be reshaped.
  const state = applicationState;
  rememberForUndo();
  const copiedElement = JSON.parse(JSON.stringify(existingElement));
  copiedElement.id = createElementIdentifier(existingElement.element_type);
  copiedElement.note = 'modified copy of ' + existingElement.id + (existingElement.note ? ' — ' + existingElement.note : '');
  delete copiedElement.status;
  state.sketch.elements.push(copiedElement);
  state.selectedElementId = copiedElement.id;
  markSketchChanged();
  notify('selection-changed');
  return copiedElement;
}

// ---- plan geometry ----------------------------------------------------------------

export function roundToCentimeter(value) {
  return Math.round(value * 100) / 100;
}

export function distanceBetween(firstPoint, secondPoint) {
  return Math.hypot(secondPoint[0] - firstPoint[0], secondPoint[1] - firstPoint[1]);
}

export function polygonAreaSquareMeters(points) {
  let doubledArea = 0;
  for (let pointIndex = 0; pointIndex < points.length; pointIndex += 1) {
    const currentPoint = points[pointIndex];
    const nextPoint = points[(pointIndex + 1) % points.length];
    doubledArea += currentPoint[0] * nextPoint[1] - nextPoint[0] * currentPoint[1];
  }
  return Math.abs(doubledArea) / 2;
}

export function polylineLengthMeters(points, isClosed) {
  let totalLength = 0;
  const segmentCount = isClosed ? points.length : points.length - 1;
  for (let pointIndex = 0; pointIndex < segmentCount; pointIndex += 1) {
    totalLength += distanceBetween(points[pointIndex], points[(pointIndex + 1) % points.length]);
  }
  return totalLength;
}

export function isPointInsidePolygon(point, polygonPoints) {
  let isInside = false;
  for (let currentIndex = 0, previousIndex = polygonPoints.length - 1; currentIndex < polygonPoints.length; previousIndex = currentIndex, currentIndex += 1) {
    const currentPoint = polygonPoints[currentIndex];
    const previousPoint = polygonPoints[previousIndex];
    const crossesHorizontalRay = (currentPoint[1] > point[1]) !== (previousPoint[1] > point[1]);
    if (crossesHorizontalRay) {
      const crossingX = (previousPoint[0] - currentPoint[0]) * (point[1] - currentPoint[1]) / (previousPoint[1] - currentPoint[1]) + currentPoint[0];
      if (point[0] < crossingX) {
        isInside = !isInside;
      }
    }
  }
  return isInside;
}

export function distanceToSegment(point, segmentStart, segmentEnd) {
  const segmentX = segmentEnd[0] - segmentStart[0];
  const segmentY = segmentEnd[1] - segmentStart[1];
  const squaredSegmentLength = segmentX * segmentX + segmentY * segmentY;
  let positionAlongSegment = 0;
  if (squaredSegmentLength > 0) {
    positionAlongSegment = ((point[0] - segmentStart[0]) * segmentX + (point[1] - segmentStart[1]) * segmentY) / squaredSegmentLength;
    positionAlongSegment = Math.max(0, Math.min(1, positionAlongSegment));
  }
  return Math.hypot(
    point[0] - (segmentStart[0] + positionAlongSegment * segmentX),
    point[1] - (segmentStart[1] + positionAlongSegment * segmentY)
  );
}

export function distanceToPolyline(point, points, isClosed) {
  let smallestDistance = Infinity;
  const segmentCount = isClosed ? points.length : points.length - 1;
  for (let pointIndex = 0; pointIndex < segmentCount; pointIndex += 1) {
    smallestDistance = Math.min(
      smallestDistance,
      distanceToSegment(point, points[pointIndex], points[(pointIndex + 1) % points.length])
    );
  }
  return smallestDistance;
}

export function polygonCentroid(points) {
  let sumX = 0;
  let sumY = 0;
  for (const point of points) {
    sumX += point[0];
    sumY += point[1];
  }
  return [sumX / points.length, sumY / points.length];
}

export function rectangleFromThreePoints(firstCorner, secondCorner, depthPoint) {
  // First edge from firstCorner to secondCorner; depthPoint sets the perpendicular depth.
  const edgeX = secondCorner[0] - firstCorner[0];
  const edgeY = secondCorner[1] - firstCorner[1];
  const edgeLength = Math.hypot(edgeX, edgeY);
  if (edgeLength === 0) {
    return [firstCorner, secondCorner];
  }
  const normalX = -edgeY / edgeLength;
  const normalY = edgeX / edgeLength;
  const depthMeters = (depthPoint[0] - secondCorner[0]) * normalX + (depthPoint[1] - secondCorner[1]) * normalY;
  return [
    firstCorner,
    secondCorner,
    [secondCorner[0] + normalX * depthMeters, secondCorner[1] + normalY * depthMeters],
    [firstCorner[0] + normalX * depthMeters, firstCorner[1] + normalY * depthMeters],
  ];
}

export function formatArea(areaSquareMeters) {
  if (areaSquareMeters >= 10000) {
    return Math.round(areaSquareMeters).toLocaleString('en-US') + ' m² (' + (areaSquareMeters / 10000).toFixed(2) + ' ha)';
  }
  return Math.round(areaSquareMeters).toLocaleString('en-US') + ' m²';
}

export function formatNumber(value, fractionDigits) {
  if (value === null || value === undefined) {
    return '–';
  }
  return Number(value).toLocaleString('en-US', {
    maximumFractionDigits: fractionDigits === undefined ? 0 : fractionDigits,
    minimumFractionDigits: fractionDigits === undefined ? 0 : fractionDigits,
  });
}
