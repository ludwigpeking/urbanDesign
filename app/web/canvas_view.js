// Plan view: drawing of all layers on one canvas, and the pointer / keyboard tools.

import {
  applicationState, subscribe, notify, sketchLevels, levelsFromTopToBottom, elementTypeOf, isElementOnLevel,
  findElement, selectedElement, elementColor, elementWidthMeters, rememberForUndo, markSketchChanged,
  undo, redo, addElement, deleteElement, duplicateElement, adoptExistingElement, roundToCentimeter,
  distanceBetween, polygonAreaSquareMeters, polylineLengthMeters, isPointInsidePolygon, distanceToPolyline,
  polygonCentroid, rectangleFromThreePoints, formatArea, formatNumber,
  elementLayerKey, isElementLayerVisible, isElementLayerLocked, elementAppliesToAllLevels,
  copyElementsToClipboard, pasteClipboardElements, pasteableClipboardElements, selectedElements,
  deleteElements, duplicateElements, selectedReferenceElements, isExistingElementDemolished, setExistingElementsDemolished,
  selectableContextBuildings, selectedContextBuildings, isContextBuildingDemolished, setContextBuildingsDemolished,
} from './state.js';

const SNAP_DISTANCE_PIXELS = 10;
const HANDLE_RADIUS_PIXELS = 5;
const HANDLE_HIT_DISTANCE_PIXELS = 9;
const DRAG_START_DISTANCE_PIXELS = 4;
const POINT_MARKER_RADIUS_PIXELS = 8;
const FIT_VIEW_WIDTH_METERS = 1150;
const MINIMUM_PIXELS_PER_METER = 0.05;
const MAXIMUM_PIXELS_PER_METER = 40;
const GRID_SPACING_METERS = 100;
const ANGLE_SNAP_STEP_RADIANS = Math.PI / 4;
const DUPLICATE_OFFSET_METERS = [15, -15];
const ROTATION_HANDLE_GAP_PIXELS = 30;
const ROTATION_HANDLE_RADIUS_PIXELS = 7;
const ROTATION_SNAP_STEP_RADIANS = Math.PI / 12;
const ROTATION_CURSOR = 'url("data:image/svg+xml,' + encodeURIComponent(
  '<svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" viewBox="0 0 24 24" fill="none" stroke-linecap="round" stroke-linejoin="round">' +
  '<path d="M19.5 12a7.5 7.5 0 1 1-2.6-5.7M17.5 2v4.6h-4.6" stroke="white" stroke-width="4.5"/>' +
  '<path d="M19.5 12a7.5 7.5 0 1 1-2.6-5.7M17.5 2v4.6h-4.6" stroke="black" stroke-width="2"/>' +
  '</svg>'
) + '") 12 12, alias';

const GENERAL_TOOL_HINTS = {
  select: 'Click to select · Shift+click adds to the selection, Alt+click removes · click an existing (grey) element to select it, Delete marks it as demolished · drag to move · drag a white handle to reshape · drag the round handle to rotate (Shift = 15° steps) · Ctrl+C / Ctrl+V copy and paste, also onto another level · Alt+click an existing (grey) element to copy it into the sketch',
  pan: 'Drag to move the drawing · wheel zooms',
  measure: 'Click points to measure distance and area · Esc clears',
};

let canvas = null;
let context = null;
let isRenderScheduled = false;
let activeDrag = null;
let isSpaceKeyDown = false;
let isShiftKeyDown = false;
let snapIndicator = null;
let isPointerOverRotationHandle = false;

// ---- view transform -----------------------------------------------------------------

function canvasWidth() { return canvas.clientWidth; }
function canvasHeight() { return canvas.clientHeight; }

export function worldToScreen(worldPoint) {
  const view = applicationState.view;
  const offsetX = worldPoint[0] - view.centerX;
  const offsetY = worldPoint[1] - view.centerY;
  const cosine = Math.cos(view.rotationRadians);
  const sine = Math.sin(view.rotationRadians);
  return [
    canvasWidth() / 2 + view.pixelsPerMeter * (cosine * offsetX - sine * offsetY),
    canvasHeight() / 2 - view.pixelsPerMeter * (sine * offsetX + cosine * offsetY),
  ];
}

export function screenToWorld(screenPoint) {
  const view = applicationState.view;
  const rotatedX = (screenPoint[0] - canvasWidth() / 2) / view.pixelsPerMeter;
  const rotatedY = (canvasHeight() / 2 - screenPoint[1]) / view.pixelsPerMeter;
  const cosine = Math.cos(view.rotationRadians);
  const sine = Math.sin(view.rotationRadians);
  return [
    view.centerX + cosine * rotatedX + sine * rotatedY,
    view.centerY - sine * rotatedX + cosine * rotatedY,
  ];
}

function applyWorldTransform() {
  const view = applicationState.view;
  const devicePixelRatio = window.devicePixelRatio || 1;
  const scale = view.pixelsPerMeter;
  const cosine = Math.cos(view.rotationRadians);
  const sine = Math.sin(view.rotationRadians);
  context.setTransform(
    devicePixelRatio * scale * cosine,
    -devicePixelRatio * scale * sine,
    -devicePixelRatio * scale * sine,
    -devicePixelRatio * scale * cosine,
    devicePixelRatio * (canvasWidth() / 2 - scale * (cosine * view.centerX - sine * view.centerY)),
    devicePixelRatio * (canvasHeight() / 2 + scale * (sine * view.centerX + cosine * view.centerY))
  );
}

function applyScreenTransform() {
  const devicePixelRatio = window.devicePixelRatio || 1;
  context.setTransform(devicePixelRatio, 0, 0, devicePixelRatio, 0, 0);
}

function metersPerPixel() {
  return 1 / applicationState.view.pixelsPerMeter;
}

function trackAxisAngleRadians() {
  // Mathematical angle (counter-clockwise from east) of the track direction.
  const site = applicationState.siteConfig;
  const azimuthDegrees = site && site.track_azimuth_degrees !== undefined ? site.track_azimuth_degrees : 90;
  return (90 - azimuthDegrees) * Math.PI / 180;
}

export function fitView() {
  const view = applicationState.view;
  view.centerX = 0;
  view.centerY = 0;
  const site = applicationState.siteConfig;
  const fitViewWidthMeters = site && site.fit_view_width_meters ? site.fit_view_width_meters : FIT_VIEW_WIDTH_METERS;
  view.pixelsPerMeter = Math.min(canvasWidth(), canvasHeight()) / fitViewWidthMeters;
  requestRender();
}

export function setTrackAligned(isTrackAligned) {
  applicationState.isTrackAligned = isTrackAligned;
  applicationState.view.rotationRadians = isTrackAligned ? -trackAxisAngleRadians() : 0;
  requestRender();
}

function zoomAtScreenPoint(screenPoint, zoomFactor) {
  const view = applicationState.view;
  const worldPointBeforeZoom = screenToWorld(screenPoint);
  view.pixelsPerMeter = Math.max(MINIMUM_PIXELS_PER_METER, Math.min(MAXIMUM_PIXELS_PER_METER, view.pixelsPerMeter * zoomFactor));
  const worldPointAfterZoom = screenToWorld(screenPoint);
  view.centerX += worldPointBeforeZoom[0] - worldPointAfterZoom[0];
  view.centerY += worldPointBeforeZoom[1] - worldPointAfterZoom[1];
  requestRender();
}

// ---- drawing primitives ---------------------------------------------------------------

function tracePolygon(points) {
  context.beginPath();
  for (let pointIndex = 0; pointIndex < points.length; pointIndex += 1) {
    if (pointIndex === 0) {
      context.moveTo(points[pointIndex][0], points[pointIndex][1]);
    } else {
      context.lineTo(points[pointIndex][0], points[pointIndex][1]);
    }
  }
  context.closePath();
}

function tracePolyline(points) {
  context.beginPath();
  for (let pointIndex = 0; pointIndex < points.length; pointIndex += 1) {
    if (pointIndex === 0) {
      context.moveTo(points[pointIndex][0], points[pointIndex][1]);
    } else {
      context.lineTo(points[pointIndex][0], points[pointIndex][1]);
    }
  }
}

function scaledDash(dashPixels) {
  const pixelSize = metersPerPixel();
  return dashPixels.map(function toMeters(dashLength) { return dashLength * pixelSize; });
}

function drawHatch(points, color, opacityMultiplier) {
  let minimumX = Infinity;
  let minimumY = Infinity;
  let maximumX = -Infinity;
  let maximumY = -Infinity;
  for (const point of points) {
    minimumX = Math.min(minimumX, point[0]);
    minimumY = Math.min(minimumY, point[1]);
    maximumX = Math.max(maximumX, point[0]);
    maximumY = Math.max(maximumY, point[1]);
  }
  const hatchSpacingMeters = Math.max(9 * metersPerPixel(), 2);
  const boxHeight = maximumY - minimumY;
  context.save();
  tracePolygon(points);
  context.clip();
  context.beginPath();
  for (let startX = minimumX - boxHeight; startX < maximumX; startX += hatchSpacingMeters) {
    context.moveTo(startX, minimumY);
    context.lineTo(startX + boxHeight, maximumY);
  }
  context.strokeStyle = color;
  context.globalAlpha = opacityMultiplier * 0.8;
  context.lineWidth = 1 * metersPerPixel();
  context.setLineDash([]);
  context.stroke();
  context.restore();
}

function drawElement(element, drawingStyle, opacityMultiplier) {
  // drawingStyle: 'normal' | 'reference' (existing survey under a proposal).
  // opacityMultiplier: 1 for the active level, smaller for the faded other levels.
  const elementType = elementTypeOf(element);
  if (!elementType || !element.points || !element.points.length) {
    return;
  }
  const pixelSize = metersPerPixel();
  const color = elementColor(element);
  let fillOpacity = elementType.fill_opacity;
  let strokeColor = color;
  let strokeOpacity = 1;
  if (drawingStyle === 'reference') {
    fillOpacity = Math.min(fillOpacity, 0.6) * 0.45;
    strokeOpacity = 0.55;
  }
  context.save();
  if (elementType.geometry === 'polygon') {
    if (element.points.length >= 3) {
      tracePolygon(element.points);
      if (fillOpacity > 0) {
        context.globalAlpha = opacityMultiplier * fillOpacity;
        context.fillStyle = color;
        context.fill();
      }
      if (elementType.hatch) {
        drawHatch(element.points, color, opacityMultiplier);
        tracePolygon(element.points);
      }
      context.globalAlpha = opacityMultiplier * strokeOpacity;
      context.strokeStyle = strokeColor;
      context.lineWidth = (drawingStyle === 'normal' ? 1.6 : 1) * pixelSize;
      context.setLineDash(elementType.line_dash ? scaledDash(elementType.line_dash) : []);
      context.stroke();
    }
  } else if (elementType.geometry === 'polyline') {
    if (element.points.length >= 2) {
      tracePolyline(element.points);
      context.lineCap = 'butt';
      context.lineJoin = 'miter';
      context.miterLimit = 2;
      context.globalAlpha = opacityMultiplier * (drawingStyle === 'reference' ? fillOpacity + 0.12 : fillOpacity);
      context.strokeStyle = color;
      context.lineWidth = Math.max(elementWidthMeters(element), 1.5 * pixelSize);
      context.stroke();
      context.globalAlpha = opacityMultiplier * strokeOpacity * (drawingStyle === 'normal' ? 0.9 : 0.5);
      context.strokeStyle = strokeColor;
      context.lineWidth = 1 * pixelSize;
      context.stroke();
    }
  } else {
    const markerRadius = POINT_MARKER_RADIUS_PIXELS * pixelSize;
    context.beginPath();
    context.arc(element.points[0][0], element.points[0][1], markerRadius, 0, Math.PI * 2);
    context.globalAlpha = opacityMultiplier * (drawingStyle === 'normal' ? 1 : 0.5);
    context.fillStyle = color;
    context.fill();
    context.strokeStyle = '#ffffff';
    context.lineWidth = 1.5 * pixelSize;
    context.stroke();
  }
  context.restore();
}

function drawAerial() {
  const state = applicationState;
  if (!state.visibility.aerial || !state.aerialImage || !state.aerialExtent) {
    return;
  }
  const extent = state.aerialExtent;
  context.save();
  context.globalAlpha = state.aerialOpacity;
  context.scale(1, -1);
  context.imageSmoothingQuality = 'high';
  context.drawImage(state.aerialImage, extent.west, -extent.north, extent.east - extent.west, extent.north - extent.south);
  context.restore();
}

function drawGrid() {
  if (!applicationState.visibility.grid) {
    return;
  }
  const corners = [
    screenToWorld([0, 0]), screenToWorld([canvasWidth(), 0]),
    screenToWorld([0, canvasHeight()]), screenToWorld([canvasWidth(), canvasHeight()]),
  ];
  const minimumX = Math.min.apply(null, corners.map(function getX(corner) { return corner[0]; }));
  const maximumX = Math.max.apply(null, corners.map(function getX(corner) { return corner[0]; }));
  const minimumY = Math.min.apply(null, corners.map(function getY(corner) { return corner[1]; }));
  const maximumY = Math.max.apply(null, corners.map(function getY(corner) { return corner[1]; }));
  let spacing = GRID_SPACING_METERS;
  if (applicationState.view.pixelsPerMeter > 4) {
    spacing = 10;
  } else if (applicationState.view.pixelsPerMeter < 0.25) {
    spacing = 500;
  }
  context.save();
  context.beginPath();
  for (let gridX = Math.floor(minimumX / spacing) * spacing; gridX <= maximumX; gridX += spacing) {
    context.moveTo(gridX, minimumY);
    context.lineTo(gridX, maximumY);
  }
  for (let gridY = Math.floor(minimumY / spacing) * spacing; gridY <= maximumY; gridY += spacing) {
    context.moveTo(minimumX, gridY);
    context.lineTo(maximumX, gridY);
  }
  context.strokeStyle = 'rgba(255, 255, 255, 0.16)';
  context.lineWidth = 1 * metersPerPixel();
  context.stroke();
  context.restore();
}

function drawSiteLayerShapes(layers, options) {
  // options: buildingStroke, buildingFill, stationStroke, railStroke, platformFill, roadStroke, showRoads
  const pixelSize = metersPerPixel();
  context.save();
  if (options.showRoads) {
    context.strokeStyle = options.roadStroke;
    context.lineCap = 'round';
    for (const road of layers.roads) {
      if (road.highway_class === 'footway' || road.highway_class === 'steps' || road.highway_class === 'path' || road.highway_class === 'cycleway') {
        continue;
      }
      tracePolyline(road.points);
      context.lineWidth = Math.max(road.width_meters, 1.2 * pixelSize);
      context.stroke();
    }
  }
  if (options.buildingStroke) {
    for (const building of layers.buildings) {
      if (building.is_building_part || building.layer < 0 || (options.isBuildingSkipped && options.isBuildingSkipped(building))) {
        continue;
      }
      tracePolygon(building.exterior);
      if (building.is_station_building) {
        context.strokeStyle = options.stationStroke;
        context.lineWidth = 2 * pixelSize;
      } else {
        if (options.buildingFill) {
          context.fillStyle = options.buildingFill;
          context.fill();
        }
        context.strokeStyle = options.buildingStroke;
        context.lineWidth = 0.8 * pixelSize;
      }
      context.stroke();
    }
  }
  if (options.railStroke) {
    context.strokeStyle = options.railStroke;
    context.lineWidth = 1 * pixelSize;
    for (const track of layers.rail_tracks) {
      if (track.kind !== 'rail' || track.is_tunnel) {
        continue;
      }
      tracePolyline(track.points);
      context.stroke();
    }
    context.fillStyle = options.platformFill;
    for (const platform of layers.platforms) {
      if (platform.layer < 0 || platform.is_bus) {
        continue;
      }
      if (platform.geometry_kind === 'polygon') {
        tracePolygon(platform.exterior);
        context.fill();
      } else {
        tracePolyline(platform.points);
        context.save();
        context.strokeStyle = options.platformFill;
        context.lineWidth = Math.max(6, 2 * pixelSize);
        context.stroke();
        context.restore();
      }
    }
  }
  context.restore();
}

function drawMetro(layers, color) {
  // Subway lines and rail tunnels (dashed), underground platforms (bars), stations (discs), entrances (squares).
  const pixelSize = metersPerPixel();
  context.save();
  context.strokeStyle = color;
  context.fillStyle = color;
  context.lineWidth = 2.2 * pixelSize;
  context.setLineDash(scaledDash([7, 4]));
  for (const track of layers.rail_tracks) {
    if (track.kind === 'subway' || track.is_tunnel) {
      tracePolyline(track.points);
      context.stroke();
    }
  }
  context.setLineDash([]);
  for (const platform of layers.platforms) {
    if (platform.is_bus || !(platform.layer < 0 || platform.is_tunnel || platform.is_subway)) {
      continue;
    }
    if (platform.geometry_kind === 'polygon') {
      tracePolygon(platform.exterior);
      context.globalAlpha = 0.7;
      context.fill();
      context.globalAlpha = 1;
    } else {
      tracePolyline(platform.points);
      context.lineWidth = Math.max(5, 3 * pixelSize);
      context.stroke();
    }
  }
  for (const point of layers.points) {
    if (!point.is_subway) {
      continue;
    }
    context.beginPath();
    if (point.kind === 'station') {
      context.arc(point.position[0], point.position[1], 7 * pixelSize, 0, Math.PI * 2);
    } else if (point.kind === 'subway_entrance') {
      context.rect(point.position[0] - 3 * pixelSize, point.position[1] - 3 * pixelSize, 6 * pixelSize, 6 * pixelSize);
    } else {
      continue;
    }
    context.fill();
    context.strokeStyle = '#ffffff';
    context.lineWidth = 1.5 * pixelSize;
    context.stroke();
    context.strokeStyle = color;
  }
  context.restore();
}

function drawMetroStationLabels(layers) {
  const labelledNames = [];
  for (const point of layers.points) {
    if (!point.is_subway || point.kind !== 'station') {
      continue;
    }
    const stationName = point.name_local || point.name;
    if (!stationName || labelledNames.indexOf(stationName) >= 0) {
      continue;
    }
    labelledNames.push(stationName);
    drawLabelAt([point.position[0], point.position[1] + 16 * metersPerPixel()], 'M ' + stationName, '#ffffff', 'rgba(170, 0, 200, 0.85)');
  }
}

function drawLandmarkLabels(landmarks) {
  // Names of the buildings that have a detailed model, at their place on the plan.
  for (const landmark of landmarks) {
    const shortName = landmark.display_name.split(/[,(（/]/)[0].trim();
    drawLabelAt(
      landmark.site_position_meters, shortName + '  ' + Math.round(landmark.top_height_meters) + ' m', '#ffffff', 'rgba(20, 60, 110, 0.85)'
    );
  }
}

function drawContextBuildingMarks() {
  // City buildings the sketch removes: red dashed outline. Selected city buildings: yellow outline.
  const state = applicationState;
  const pixelSize = metersPerPixel();
  context.save();
  for (const building of selectableContextBuildings()) {
    const isDemolished = isContextBuildingDemolished(building.osm_id);
    const isSelected = state.selectedContextBuildingIds.indexOf(building.osm_id) >= 0;
    if (!isDemolished && !isSelected) {
      continue;
    }
    tracePolygon(building.exterior);
    if (isDemolished) {
      context.fillStyle = 'rgba(255, 59, 48, 0.10)';
      context.fill();
      context.strokeStyle = '#ff3b30';
      context.lineWidth = 1.2 * pixelSize;
      context.setLineDash([5 * pixelSize, 4 * pixelSize]);
      context.stroke();
      context.setLineDash([]);
    }
    if (isSelected) {
      context.strokeStyle = '#ffd400';
      context.lineWidth = 2.5 * pixelSize;
      context.stroke();
    }
  }
  context.restore();
}

function contextBuildingAt(worldPoint) {
  // The smallest visible city building under the point, or null. Not offered while the survey itself is edited.
  const state = applicationState;
  if (!state.visibility.contextBuildings || !state.sketch || state.sketch.sketch_role === 'existing_survey') {
    return null;
  }
  let smallestBuilding = null;
  let smallestArea = Infinity;
  for (const building of selectableContextBuildings()) {
    if (!isPointInsidePolygon(worldPoint, building.exterior)) {
      continue;
    }
    const area = polygonAreaSquareMeters(building.exterior);
    if (area < smallestArea) {
      smallestArea = area;
      smallestBuilding = building;
    }
  }
  return smallestBuilding;
}

function drawContext() {
  const state = applicationState;
  if (!state.siteLayers) {
    return;
  }
  drawSiteLayerShapes(state.siteLayers.layers, {
    showRoads: state.visibility.contextRoads,
    roadStroke: 'rgba(255, 255, 255, 0.28)',
    buildingStroke: state.visibility.contextBuildings ? 'rgba(255, 255, 255, 0.75)' : null,
    buildingFill: 'rgba(255, 255, 255, 0.10)',
    stationStroke: 'rgba(255, 255, 255, 0.0)',
    railStroke: null,
    platformFill: null,
    isBuildingSkipped: function isDemolished(building) { return isContextBuildingDemolished(building.osm_id); },
  });
  if (state.visibility.contextBuildings) {
    drawContextBuildingMarks();
  }
  if (state.visibility.metro) {
    drawMetro(state.siteLayers.layers, '#e040fb');
  }
}

function drawComparison() {
  const comparison = applicationState.comparison;
  if (!comparison.layers) {
    return;
  }
  context.save();
  context.translate(comparison.offsetX, comparison.offsetY);
  context.rotate(comparison.rotationDegrees * Math.PI / 180);
  drawSiteLayerShapes(comparison.layers, {
    showRoads: true,
    roadStroke: 'rgba(0, 229, 255, 0.16)',
    buildingStroke: 'rgba(0, 229, 255, 0.85)',
    buildingFill: 'rgba(0, 229, 255, 0.10)',
    stationStroke: 'rgba(255, 61, 240, 1)',
    railStroke: 'rgba(255, 235, 59, 0.85)',
    platformFill: 'rgba(255, 152, 0, 0.55)',
  });
  context.restore();
}

function referenceElementsOnLevel(levelKey) {
  const state = applicationState;
  if (!state.existingSketch) {
    return [];
  }
  return state.existingSketch.elements.filter(function onVisibleLevel(element) {
    return isElementOnLevel(element, levelKey) && isElementLayerVisible(element, true);
  });
}

function adoptableReferenceElementsOnLevel(levelKey) {
  return referenceElementsOnLevel(levelKey).filter(function isUnlocked(element) {
    return !isElementLayerLocked(element, true);
  });
}

function sketchElementsOnLevel(levelKey) {
  const state = applicationState;
  if (!state.sketch) {
    return [];
  }
  return state.sketch.elements.filter(function onVisibleLevel(element) {
    return isElementOnLevel(element, levelKey) && isElementLayerVisible(element, false);
  });
}

function editableSketchElementsOnLevel(levelKey) {
  return sketchElementsOnLevel(levelKey).filter(function isUnlocked(element) {
    return !isElementLayerLocked(element, false);
  });
}

const LAYER_DISPLAY_NAMES = {
  sketch: 'sketch',
  existingStation: 'existing station',
  existingRail: 'existing platforms + tracks',
};

function blockedLayerMessage(elementTypeKey) {
  // Text explaining why a new element of this type cannot be drawn now, or null when it can.
  const state = applicationState;
  const layerKey = elementLayerKey({ element_type: elementTypeKey }, false);
  const elementType = state.elementTypesByKey[elementTypeKey];
  const elementTypeLabel = elementType ? elementType.label : elementTypeKey;
  if (state.lockedElementTypes[elementTypeKey]) {
    return elementTypeLabel + ' elements are locked — unlock them in the tool list to draw.';
  }
  if (state.hiddenElementTypes[elementTypeKey]) {
    return elementTypeLabel + ' elements are hidden — show them in the tool list to draw.';
  }
  if (state.locks[layerKey]) {
    return 'The ' + LAYER_DISPLAY_NAMES[layerKey] + ' layer is locked — unlock it in Layers to draw.';
  }
  if (!state.visibility[layerKey]) {
    return 'The ' + LAYER_DISPLAY_NAMES[layerKey] + ' layer is hidden — show it in Layers to draw.';
  }
  return null;
}

function releaseSelectionOnHiddenOrLockedLayer() {
  const state = applicationState;
  const remainingElements = selectedElements().filter(function isStillEditable(element) {
    return isElementLayerVisible(element, false) && !isElementLayerLocked(element, false);
  });
  if (remainingElements.length !== state.selectedElementIds.length) {
    state.selectedElementIds = remainingElements.map(function getId(element) { return element.id; });
    state.selectedVertexIndex = null;
    notify('selection-changed');
  }
}

function templatedSolidsOnActiveLevel() {
  // Buildings that are shown by a building template, as worked out by the last evaluation of the sketch.
  const state = applicationState;
  if (!state.evaluation) {
    return [];
  }
  return state.evaluation.solids.filter(function isShownTemplate(solid) {
    const isReference = solid.origin === 'existing' && Boolean(state.existingSketch);
    return Boolean(solid.template) && solid.level_key === state.activeLevelKey
      && isElementLayerVisible({ element_type: solid.element_type }, isReference);
  });
}

function templatePointToWorld(template, localX, localY) {
  const angle = template.rotation_degrees * Math.PI / 180;
  return [
    template.center_x + Math.cos(angle) * localX - Math.sin(angle) * localY,
    template.center_y + Math.sin(angle) * localX + Math.cos(angle) * localY,
  ];
}

function drawTemplateFits() {
  // Dashed rectangle = the size the template is built at; yellow arrow = its front.
  // A template that takes the outline as its floor plate has no rectangle of its own: only the arrow is drawn.
  const pixelSize = metersPerPixel();
  for (const solid of templatedSolidsOnActiveLevel()) {
    const template = solid.template;
    const halfWidth = template.width_meters / 2;
    const halfDepth = template.depth_meters / 2;
    context.save();
    tracePolygon([
      templatePointToWorld(template, -halfWidth, -halfDepth), templatePointToWorld(template, halfWidth, -halfDepth),
      templatePointToWorld(template, halfWidth, halfDepth), templatePointToWorld(template, -halfWidth, halfDepth),
    ]);
    if (!template.is_outline_following) {
      context.strokeStyle = '#ffffff';
      context.lineWidth = 1.4 * pixelSize;
      context.setLineDash(scaledDash([8, 4, 2, 4]));
      context.stroke();
      context.setLineDash([]);
    }
    const arrowHalfWidth = Math.min(6, template.width_meters * 0.12);
    tracePolygon([
      templatePointToWorld(template, -arrowHalfWidth, -halfDepth), templatePointToWorld(template, arrowHalfWidth, -halfDepth),
      templatePointToWorld(template, 0, -halfDepth - 1.5 * arrowHalfWidth),
    ]);
    context.fillStyle = '#ffd400';
    context.fill();
    context.strokeStyle = '#111111';
    context.lineWidth = 1 * pixelSize;
    context.stroke();
    context.restore();
  }
}

function drawDemolitionMark(element) {
  // Red dashed outline on an existing element that the proposal removes.
  const elementType = elementTypeOf(element);
  if (!elementType || !element.points || !element.points.length) {
    return;
  }
  const pixelSize = metersPerPixel();
  context.save();
  if (elementType.geometry === 'polygon' && element.points.length >= 3) {
    tracePolygon(element.points);
  } else if (elementType.geometry === 'polyline' && element.points.length >= 2) {
    tracePolyline(element.points);
  } else {
    context.beginPath();
    context.arc(element.points[0][0], element.points[0][1], (POINT_MARKER_RADIUS_PIXELS + 2) * pixelSize, 0, Math.PI * 2);
  }
  context.strokeStyle = '#ff3b30';
  context.lineWidth = 1.8 * pixelSize;
  context.setLineDash(scaledDash([7, 5]));
  context.stroke();
  context.restore();
}

function drawLevelElements(levelKey, opacityMultiplier, skipsElementsOfAllLevels) {
  // Elements that apply to all levels are drawn once, with the active level.
  for (const element of referenceElementsOnLevel(levelKey)) {
    if (!skipsElementsOfAllLevels || !elementAppliesToAllLevels(element)) {
      const isDemolished = isExistingElementDemolished(element.id);
      drawElement(element, 'reference', opacityMultiplier * (isDemolished ? 0.3 : 1));
      if (isDemolished && !skipsElementsOfAllLevels) {
        drawDemolitionMark(element);
      }
    }
  }
  for (const element of sketchElementsOnLevel(levelKey)) {
    if (!skipsElementsOfAllLevels || !elementAppliesToAllLevels(element)) {
      drawElement(element, 'normal', opacityMultiplier);
    }
  }
}

// ---- rotation handle: turns the selected elements around their common centre ---------------

function isFreeStandingTemplateElement(element) {
  const template = (applicationState.buildingTemplates || []).find(function matchesKey(candidate) {
    return candidate.template_key === element.building_template;
  });
  return Boolean(template) && Boolean(template.is_free_standing);
}

function rotatableSelectedElements() {
  const state = applicationState;
  if (state.activeToolKey !== 'select') {
    return [];
  }
  const elements = selectedElements().filter(function isOnActiveLevel(element) {
    return isElementOnLevel(element, state.activeLevelKey) && element.points && element.points.length;
  });
  let pointCount = 0;
  for (const element of elements) {
    pointCount += element.points.length;
  }
  // One single point has nothing to turn, unless it stands for a building with a front.
  return pointCount >= 2 || elements.some(isFreeStandingTemplateElement) ? elements : [];
}

function rotationHandleGeometry() {
  // Pivot = mean of all selected points (it stays in place when the points turn around it). The handle stands
  // above the selection on the screen; while it is dragged it follows the rotation.
  const elements = rotatableSelectedElements();
  if (!elements.length) {
    return null;
  }
  let pivotPoint = null;
  if (activeDrag && activeDrag.kind === 'rotation') {
    pivotPoint = activeDrag.pivotPoint;
  } else {
    const allPoints = [];
    for (const element of elements) {
      for (const point of element.points) {
        allPoints.push(point);
      }
    }
    pivotPoint = polygonCentroid(allPoints);
  }
  let selectionRadiusMeters = 0;
  for (const element of elements) {
    for (const point of element.points) {
      selectionRadiusMeters = Math.max(selectionRadiusMeters, distanceBetween(pivotPoint, point));
    }
  }
  const draggedAngleRadians = activeDrag && activeDrag.kind === 'rotation' ? activeDrag.rotationRadians : 0;
  const handleAngleRadians = Math.PI / 2 - applicationState.view.rotationRadians + draggedAngleRadians;
  const handleDistanceMeters = selectionRadiusMeters + ROTATION_HANDLE_GAP_PIXELS * metersPerPixel();
  const direction = [Math.cos(handleAngleRadians), Math.sin(handleAngleRadians)];
  return {
    elements: elements,
    pivotPoint: pivotPoint,
    stemStartPoint: [pivotPoint[0] + direction[0] * selectionRadiusMeters, pivotPoint[1] + direction[1] * selectionRadiusMeters],
    handlePoint: [pivotPoint[0] + direction[0] * handleDistanceMeters, pivotPoint[1] + direction[1] * handleDistanceMeters],
  };
}

function isRotationHandleAt(worldPoint) {
  const handleGeometry = rotationHandleGeometry();
  return Boolean(handleGeometry)
    && distanceBetween(worldPoint, handleGeometry.handlePoint) <= (ROTATION_HANDLE_RADIUS_PIXELS + 3) * metersPerPixel();
}

function drawRotationHandle() {
  const handleGeometry = rotationHandleGeometry();
  if (!handleGeometry) {
    return;
  }
  const pixelSize = metersPerPixel();
  const pivotPoint = handleGeometry.pivotPoint;
  const handlePoint = handleGeometry.handlePoint;
  context.save();
  context.setLineDash([]);
  for (const stroke of [{ color: '#ffffff', widthPixels: 3 }, { color: '#111111', widthPixels: 1 }]) {
    context.strokeStyle = stroke.color;
    context.lineWidth = stroke.widthPixels * pixelSize;
    context.beginPath();
    context.moveTo(handleGeometry.stemStartPoint[0], handleGeometry.stemStartPoint[1]);
    context.lineTo(handlePoint[0], handlePoint[1]);
    context.moveTo(pivotPoint[0] - 5 * pixelSize, pivotPoint[1]);
    context.lineTo(pivotPoint[0] + 5 * pixelSize, pivotPoint[1]);
    context.moveTo(pivotPoint[0], pivotPoint[1] - 5 * pixelSize);
    context.lineTo(pivotPoint[0], pivotPoint[1] + 5 * pixelSize);
    context.stroke();
  }
  context.beginPath();
  context.arc(handlePoint[0], handlePoint[1], ROTATION_HANDLE_RADIUS_PIXELS * pixelSize, 0, Math.PI * 2);
  context.fillStyle = activeDrag && activeDrag.kind === 'rotation' ? '#ffd400' : '#ffffff';
  context.fill();
  context.strokeStyle = '#111111';
  context.lineWidth = 1.2 * pixelSize;
  context.stroke();
  context.beginPath();
  context.arc(handlePoint[0], handlePoint[1], 3.5 * pixelSize, 0.4, Math.PI * 1.6);
  context.stroke();
  context.restore();
}

function beginRotationDrag(rawWorldPoint) {
  const handleGeometry = rotationHandleGeometry();
  const originalPointsByElementId = {};
  const originalTemplateRotationDegreesByElementId = {};
  for (const element of handleGeometry.elements) {
    originalPointsByElementId[element.id] = JSON.parse(JSON.stringify(element.points));
    if (isFreeStandingTemplateElement(element)) {
      originalTemplateRotationDegreesByElementId[element.id] = element.building_template_rotation_degrees || 0;
    }
  }
  const pivotPoint = handleGeometry.pivotPoint;
  activeDrag = {
    kind: 'rotation', pivotPoint: pivotPoint, rotationRadians: 0, hasMoved: false,
    startPointerAngleRadians: Math.atan2(rawWorldPoint[1] - pivotPoint[1], rawWorldPoint[0] - pivotPoint[0]),
    originalPointsByElementId: originalPointsByElementId,
    originalTemplateRotationDegreesByElementId: originalTemplateRotationDegreesByElementId,
  };
}

function applyRotationDrag(rawWorldPoint, isSnappedToSteps) {
  const pivotPoint = activeDrag.pivotPoint;
  const pointerAngleRadians = Math.atan2(rawWorldPoint[1] - pivotPoint[1], rawWorldPoint[0] - pivotPoint[0]);
  let rotationRadians = pointerAngleRadians - activeDrag.startPointerAngleRadians;
  rotationRadians = Math.atan2(Math.sin(rotationRadians), Math.cos(rotationRadians));
  if (isSnappedToSteps) {
    rotationRadians = Math.round(rotationRadians / ROTATION_SNAP_STEP_RADIANS) * ROTATION_SNAP_STEP_RADIANS;
  }
  if (!activeDrag.hasMoved) {
    if (rotationRadians === 0) {
      return;
    }
    rememberForUndo();
    activeDrag.hasMoved = true;
  }
  activeDrag.rotationRadians = rotationRadians;
  const cosine = Math.cos(rotationRadians);
  const sine = Math.sin(rotationRadians);
  const rotationDegrees = rotationRadians * 180 / Math.PI;
  for (const elementId of Object.keys(activeDrag.originalPointsByElementId)) {
    const element = findElement(elementId);
    if (!element) {
      continue;
    }
    element.points = activeDrag.originalPointsByElementId[elementId].map(function turnPoint(point) {
      const offsetX = point[0] - pivotPoint[0];
      const offsetY = point[1] - pivotPoint[1];
      return [
        roundToCentimeter(pivotPoint[0] + cosine * offsetX - sine * offsetY),
        roundToCentimeter(pivotPoint[1] + sine * offsetX + cosine * offsetY),
      ];
    });
    if (elementId in activeDrag.originalTemplateRotationDegreesByElementId) {
      const turnedDegrees = activeDrag.originalTemplateRotationDegreesByElementId[elementId] + rotationDegrees;
      element.building_template_rotation_degrees = Math.round(((turnedDegrees % 360) + 360) % 360 * 10) / 10;
    }
  }
  showStatusHint(
    'Turned ' + Math.abs(rotationDegrees).toFixed(1) + '° ' + (rotationDegrees < 0 ? 'clockwise' : 'counter-clockwise') + ' · Shift = 15° steps'
  );
  notify('geometry-dragged');
}

function drawSelectionHandles(element, hasReshapeHandles) {
  const elementType = elementTypeOf(element);
  const pixelSize = metersPerPixel();
  context.save();
  context.setLineDash([]);
  if (elementType.geometry === 'polygon') {
    tracePolygon(element.points);
  } else if (elementType.geometry === 'polyline') {
    tracePolyline(element.points);
  } else {
    context.beginPath();
    context.arc(element.points[0][0], element.points[0][1], (POINT_MARKER_RADIUS_PIXELS + 4) * pixelSize, 0, Math.PI * 2);
  }
  context.strokeStyle = '#ffffff';
  context.lineWidth = 2.5 * pixelSize;
  context.stroke();
  context.strokeStyle = '#111111';
  context.lineWidth = 1 * pixelSize;
  context.setLineDash(scaledDash([5, 4]));
  context.stroke();
  context.setLineDash([]);
  if (hasReshapeHandles && elementType.geometry !== 'point') {
    const segmentCount = elementType.geometry === 'polygon' ? element.points.length : element.points.length - 1;
    for (let pointIndex = 0; pointIndex < segmentCount; pointIndex += 1) {
      const currentPoint = element.points[pointIndex];
      const nextPoint = element.points[(pointIndex + 1) % element.points.length];
      context.beginPath();
      context.arc((currentPoint[0] + nextPoint[0]) / 2, (currentPoint[1] + nextPoint[1]) / 2, 3 * pixelSize, 0, Math.PI * 2);
      context.fillStyle = 'rgba(255, 255, 255, 0.75)';
      context.fill();
      context.strokeStyle = '#111111';
      context.lineWidth = 0.8 * pixelSize;
      context.stroke();
    }
    for (let pointIndex = 0; pointIndex < element.points.length; pointIndex += 1) {
      const handleSize = HANDLE_RADIUS_PIXELS * pixelSize;
      context.beginPath();
      context.rect(element.points[pointIndex][0] - handleSize, element.points[pointIndex][1] - handleSize, handleSize * 2, handleSize * 2);
      context.fillStyle = pointIndex === applicationState.selectedVertexIndex ? '#ffd400' : '#ffffff';
      context.fill();
      context.strokeStyle = '#111111';
      context.lineWidth = 1.2 * pixelSize;
      context.stroke();
    }
  }
  context.restore();
}

function draftPreviewPoints() {
  const state = applicationState;
  const pointer = state.pointerWorldPosition;
  const elementType = state.elementTypesByKey[state.activeToolKey];
  const draftPoints = state.draftPoints.slice();
  if (elementType && elementType.geometry === 'polygon' && state.shapeMode === 'rectangle') {
    if (draftPoints.length === 1 && pointer) {
      return [draftPoints[0], pointer];
    }
    if (draftPoints.length === 2 && pointer) {
      return rectangleFromThreePoints(draftPoints[0], draftPoints[1], pointer);
    }
    return draftPoints;
  }
  if (pointer) {
    draftPoints.push(pointer);
  }
  return draftPoints;
}

function drawDraft() {
  const state = applicationState;
  if (!state.draftPoints.length) {
    return;
  }
  const pixelSize = metersPerPixel();
  const elementType = state.elementTypesByKey[state.activeToolKey];
  const previewPoints = draftPreviewPoints();
  const color = elementType ? elementType.color : '#ffd400';
  const isPolygon = elementType && elementType.geometry === 'polygon';
  context.save();
  if (isPolygon && previewPoints.length >= 3) {
    tracePolygon(previewPoints);
    context.globalAlpha = 0.3;
    context.fillStyle = color;
    context.fill();
    context.globalAlpha = 1;
  } else {
    tracePolyline(previewPoints);
    if (elementType && elementType.geometry === 'polyline') {
      context.globalAlpha = 0.4;
      context.strokeStyle = color;
      context.lineWidth = elementType.default_width_meters;
      context.stroke();
      context.globalAlpha = 1;
    }
  }
  context.strokeStyle = '#ffffff';
  context.lineWidth = 2 * pixelSize;
  context.stroke();
  context.strokeStyle = color;
  context.lineWidth = 1 * pixelSize;
  context.setLineDash(scaledDash([6, 4]));
  context.stroke();
  context.setLineDash([]);
  for (const draftPoint of state.draftPoints) {
    context.beginPath();
    context.arc(draftPoint[0], draftPoint[1], 3.5 * pixelSize, 0, Math.PI * 2);
    context.fillStyle = '#ffffff';
    context.fill();
  }
  context.restore();
}

function drawLabelAt(worldPoint, text, textColor, backgroundColor) {
  const screenPoint = worldToScreen(worldPoint);
  if (screenPoint[0] < -50 || screenPoint[1] < -20 || screenPoint[0] > canvasWidth() + 50 || screenPoint[1] > canvasHeight() + 20) {
    return;
  }
  context.font = '11px "Segoe UI", "Microsoft YaHei", sans-serif';
  const textWidth = context.measureText(text).width;
  context.fillStyle = backgroundColor;
  context.fillRect(screenPoint[0] - textWidth / 2 - 3, screenPoint[1] - 8, textWidth + 6, 15);
  context.fillStyle = textColor;
  context.textAlign = 'center';
  context.textBaseline = 'middle';
  context.fillText(text, screenPoint[0], screenPoint[1]);
}

function elementLabel(element, isReference) {
  const elementType = elementTypeOf(element);
  if (!elementType) {
    return null;
  }
  if (elementType.key === 'note') {
    return element.text || element.name || 'note';
  }
  if (isReference) {
    if (elementType.key === 'track' || elementType.key === 'driveway' || elementType.key === 'site_boundary') {
      return null;
    }
    return element.name || null;
  }
  if (elementType.geometry === 'polygon' && element.points.length >= 3) {
    const sizePixels = Math.sqrt(polygonAreaSquareMeters(element.points)) * applicationState.view.pixelsPerMeter;
    if (sizePixels < 45) {
      return element.name || null;
    }
    return (element.name || elementType.label) + ' · ' + formatNumber(polygonAreaSquareMeters(element.points)) + ' m²';
  }
  return element.name || null;
}

function labelAnchor(element) {
  const elementType = elementTypeOf(element);
  if (elementType.geometry === 'polyline') {
    return element.points[Math.floor((element.points.length - 1) / 2)];
  }
  return polygonCentroid(element.points);
}

function drawLabels() {
  const state = applicationState;
  if (!state.visibility.labels) {
    return;
  }
  for (const element of referenceElementsOnLevel(state.activeLevelKey)) {
    const label = elementLabel(element, true);
    if (label) {
      drawLabelAt(labelAnchor(element), label, '#e6e6e6', 'rgba(40, 42, 46, 0.6)');
    }
  }
  for (const element of sketchElementsOnLevel(state.activeLevelKey)) {
    const label = elementLabel(element, state.sketch.sketch_role === 'existing_survey' && elementTypeOf(element).key !== 'note');
    if (label) {
      drawLabelAt(labelAnchor(element), label, '#111111', 'rgba(255, 255, 255, 0.82)');
    }
  }
  for (const solid of templatedSolidsOnActiveLevel()) {
    const template = solid.template;
    const frontPoint = templatePointToWorld(template, 0, -template.depth_meters / 2 + 3 * metersPerPixel());
    drawLabelAt(frontPoint, template.display_name, '#111111', 'rgba(255, 212, 0, 0.9)');
  }
}

function drawDraftMeasurements() {
  const state = applicationState;
  const measureElement = document.getElementById('status-measure');
  if (!state.draftPoints.length) {
    measureElement.textContent = '';
    return;
  }
  const previewPoints = draftPreviewPoints();
  if (previewPoints.length < 2) {
    return;
  }
  const lastPoint = previewPoints[previewPoints.length - 1];
  const previousPoint = previewPoints[previewPoints.length - 2];
  const segmentLength = distanceBetween(previousPoint, lastPoint);
  const elementType = state.elementTypesByKey[state.activeToolKey];
  const isPolygon = (elementType && elementType.geometry === 'polygon') || (state.activeToolKey === 'measure' && previewPoints.length >= 3);
  let measureText = 'segment ' + segmentLength.toFixed(1) + ' m · total ' + polylineLengthMeters(previewPoints, false).toFixed(1) + ' m';
  if (isPolygon && previewPoints.length >= 3) {
    measureText += ' · area ' + formatArea(polygonAreaSquareMeters(previewPoints));
  }
  measureElement.textContent = measureText;
  const middlePoint = [(lastPoint[0] + previousPoint[0]) / 2, (lastPoint[1] + previousPoint[1]) / 2];
  drawLabelAt(middlePoint, segmentLength.toFixed(1) + ' m', '#111111', 'rgba(255, 212, 0, 0.92)');
}

function drawScaleBarAndNorthArrow() {
  const candidateLengths = [1, 2, 5, 10, 20, 50, 100, 200, 500, 1000, 2000];
  let barLengthMeters = candidateLengths[0];
  for (const candidateLength of candidateLengths) {
    if (candidateLength * applicationState.view.pixelsPerMeter <= 160) {
      barLengthMeters = candidateLength;
    }
  }
  const barLengthPixels = barLengthMeters * applicationState.view.pixelsPerMeter;
  const barLeft = 14;
  const barTop = canvasHeight() - 48;
  context.fillStyle = 'rgba(20, 21, 24, 0.7)';
  context.fillRect(barLeft - 6, barTop - 16, barLengthPixels + 12, 28);
  context.fillStyle = '#ffffff';
  context.fillRect(barLeft, barTop, barLengthPixels, 4);
  context.font = '11px "Segoe UI", sans-serif';
  context.textAlign = 'left';
  context.textBaseline = 'alphabetic';
  context.fillText(barLengthMeters + ' m', barLeft, barTop - 4);

  const arrowCenterX = canvasWidth() - 34;
  const arrowCenterY = canvasHeight() - 66;
  context.save();
  context.translate(arrowCenterX, arrowCenterY);
  context.fillStyle = 'rgba(20, 21, 24, 0.7)';
  context.beginPath();
  context.arc(0, 0, 22, 0, Math.PI * 2);
  context.fill();
  context.rotate(-applicationState.view.rotationRadians);
  context.beginPath();
  context.moveTo(0, -16);
  context.lineTo(7, 10);
  context.lineTo(0, 5);
  context.lineTo(-7, 10);
  context.closePath();
  context.fillStyle = '#ffffff';
  context.fill();
  context.fillStyle = '#ffd400';
  context.font = 'bold 10px "Segoe UI", sans-serif';
  context.textAlign = 'center';
  context.fillText('N', 0, -17);
  context.restore();
}

function render() {
  isRenderScheduled = false;
  const state = applicationState;
  if (!canvas || !state.protocol || state.viewMode !== 'plan') {
    return;
  }
  const devicePixelRatio = window.devicePixelRatio || 1;
  const targetWidth = Math.round(canvasWidth() * devicePixelRatio);
  const targetHeight = Math.round(canvasHeight() * devicePixelRatio);
  if (canvas.width !== targetWidth || canvas.height !== targetHeight) {
    canvas.width = targetWidth;
    canvas.height = targetHeight;
  }
  applyScreenTransform();
  context.fillStyle = '#2b2d31';
  context.fillRect(0, 0, canvasWidth(), canvasHeight());

  applyWorldTransform();
  drawAerial();
  drawGrid();
  drawContext();
  drawComparison();

  if (state.visibility.otherLevels) {
    // Other levels from the lowest to the highest, faded; the active level goes on top.
    const levelsFromBottomToTop = levelsFromTopToBottom().reverse();
    for (const level of levelsFromBottomToTop) {
      if (level.key !== state.activeLevelKey) {
        drawLevelElements(level.key, state.otherLevelsOpacity, true);
      }
    }
  }
  drawLevelElements(state.activeLevelKey, 1, false);
  drawTemplateFits();
  const currentSelections = selectedElements();
  for (const currentSelection of currentSelections) {
    if (isElementOnLevel(currentSelection, state.activeLevelKey)) {
      drawSelectionHandles(currentSelection, currentSelections.length === 1);
    }
  }
  for (const referenceSelection of selectedReferenceElements()) {
    if (isElementOnLevel(referenceSelection, state.activeLevelKey)) {
      drawSelectionHandles(referenceSelection, false);
    }
  }
  drawRotationHandle();
  drawDraft();
  if (snapIndicator) {
    context.save();
    context.beginPath();
    context.arc(snapIndicator[0], snapIndicator[1], 7 * metersPerPixel(), 0, Math.PI * 2);
    context.strokeStyle = '#00e5ff';
    context.lineWidth = 2 * metersPerPixel();
    context.stroke();
    context.restore();
  }

  applyScreenTransform();
  drawLabels();
  if (state.visibility.metro && state.visibility.labels && state.siteLayers) {
    drawMetroStationLabels(state.siteLayers.layers);
  }
  if (state.visibility.contextBuildings && state.visibility.labels && state.landmarks.length) {
    drawLandmarkLabels(state.landmarks);
  }
  drawDraftMeasurements();
  drawScaleBarAndNorthArrow();
}

export function requestRender() {
  if (!isRenderScheduled) {
    isRenderScheduled = true;
    window.requestAnimationFrame(render);
  }
}

// ---- snapping and hit testing ---------------------------------------------------------

function snapWorldPoint(rawWorldPoint, excludedElementId) {
  const state = applicationState;
  const snapDistanceMeters = SNAP_DISTANCE_PIXELS * metersPerPixel();
  let bestPoint = null;
  let bestDistance = snapDistanceMeters;
  const candidateElements = sketchElementsOnLevel(state.activeLevelKey).concat(referenceElementsOnLevel(state.activeLevelKey));
  for (const element of candidateElements) {
    if (element.id === excludedElementId) {
      continue;
    }
    for (const point of element.points) {
      const candidateDistance = distanceBetween(rawWorldPoint, point);
      if (candidateDistance < bestDistance) {
        bestDistance = candidateDistance;
        bestPoint = point;
      }
    }
  }
  if (state.draftPoints.length >= 3) {
    const firstDraftPoint = state.draftPoints[0];
    if (distanceBetween(rawWorldPoint, firstDraftPoint) < bestDistance) {
      bestPoint = firstDraftPoint;
    }
  }
  if (bestPoint) {
    snapIndicator = [bestPoint[0], bestPoint[1]];
    return [bestPoint[0], bestPoint[1]];
  }
  snapIndicator = null;
  if (isShiftKeyDown && state.draftPoints.length) {
    const anchorPoint = state.draftPoints[state.draftPoints.length - 1];
    const offsetX = rawWorldPoint[0] - anchorPoint[0];
    const offsetY = rawWorldPoint[1] - anchorPoint[1];
    const baseAngle = trackAxisAngleRadians();
    const relativeAngle = Math.atan2(offsetY, offsetX) - baseAngle;
    const snappedAngle = Math.round(relativeAngle / ANGLE_SNAP_STEP_RADIANS) * ANGLE_SNAP_STEP_RADIANS + baseAngle;
    const projectedLength = offsetX * Math.cos(snappedAngle) + offsetY * Math.sin(snappedAngle);
    return [anchorPoint[0] + projectedLength * Math.cos(snappedAngle), anchorPoint[1] + projectedLength * Math.sin(snappedAngle)];
  }
  return rawWorldPoint;
}

function isPointOnElement(worldPoint, element) {
  const elementType = elementTypeOf(element);
  if (!elementType || !element.points.length) {
    return false;
  }
  const toleranceMeters = 5 * metersPerPixel();
  if (elementType.geometry === 'polygon') {
    if (elementType.fill_opacity === 0) {
      return distanceToPolyline(worldPoint, element.points, true) <= toleranceMeters;
    }
    return element.points.length >= 3 && isPointInsidePolygon(worldPoint, element.points);
  }
  if (elementType.geometry === 'polyline') {
    return distanceToPolyline(worldPoint, element.points, false) <= Math.max(elementWidthMeters(element) / 2, toleranceMeters);
  }
  return distanceBetween(worldPoint, element.points[0]) <= (POINT_MARKER_RADIUS_PIXELS + 3) * metersPerPixel();
}

function hitPriority(element) {
  const elementType = elementTypeOf(element);
  if (elementType.geometry === 'point') {
    return 0;
  }
  if (elementType.geometry === 'polyline') {
    return 1;
  }
  return 2 + polygonAreaSquareMeters(element.points);
}

function findElementAt(worldPoint, elements) {
  const hitElements = elements.filter(function isHit(element) { return isPointOnElement(worldPoint, element); });
  hitElements.sort(function byPriority(firstElement, secondElement) { return hitPriority(firstElement) - hitPriority(secondElement); });
  return hitElements.length ? hitElements[0] : null;
}

function findHandleAt(worldPoint, element) {
  const elementType = elementTypeOf(element);
  if (!elementType || elementType.geometry === 'point') {
    return null;
  }
  const hitDistanceMeters = HANDLE_HIT_DISTANCE_PIXELS * metersPerPixel();
  for (let pointIndex = 0; pointIndex < element.points.length; pointIndex += 1) {
    if (distanceBetween(worldPoint, element.points[pointIndex]) <= hitDistanceMeters) {
      return { kind: 'vertex', index: pointIndex };
    }
  }
  const segmentCount = elementType.geometry === 'polygon' ? element.points.length : element.points.length - 1;
  for (let pointIndex = 0; pointIndex < segmentCount; pointIndex += 1) {
    const currentPoint = element.points[pointIndex];
    const nextPoint = element.points[(pointIndex + 1) % element.points.length];
    const middlePoint = [(currentPoint[0] + nextPoint[0]) / 2, (currentPoint[1] + nextPoint[1]) / 2];
    if (distanceBetween(worldPoint, middlePoint) <= hitDistanceMeters * 0.8) {
      return { kind: 'midpoint', index: pointIndex };
    }
  }
  return null;
}

// ---- tools ----------------------------------------------------------------------------

function buildToolCursor(toolKey) {
  if (toolKey === 'select') {
    return 'default';
  }
  if (toolKey === 'pan') {
    return 'grab';
  }
  const elementType = applicationState.elementTypesByKey[toolKey];
  const color = elementType ? elementType.color : '#ffd400';
  const letter = elementType ? elementType.shortcut : '';
  const cursorDrawing =
    '<svg xmlns="http://www.w3.org/2000/svg" width="32" height="32" viewBox="0 0 32 32">' +
    '<path d="M12 1v9M12 14v9M1 12h9M14 12h9" stroke="white" stroke-width="3"/>' +
    '<path d="M12 1v9M12 14v9M1 12h9M14 12h9" stroke="black" stroke-width="1"/>' +
    '<rect x="16" y="16" width="15" height="15" rx="3" fill="' + color + '" stroke="white" stroke-width="1.5"/>' +
    '<text x="23.5" y="27.5" font-family="Arial" font-size="11" font-weight="bold" text-anchor="middle" fill="white" stroke="black" stroke-width="0.4">' + letter + '</text>' +
    '</svg>';
  return 'url("data:image/svg+xml,' + encodeURIComponent(cursorDrawing) + '") 12 12, crosshair';
}

function updateCursorAndHint() {
  const state = applicationState;
  if (isSpaceKeyDown) {
    canvas.style.cursor = 'grab';
  } else if (isPointerOverRotationHandle && state.activeToolKey === 'select') {
    canvas.style.cursor = ROTATION_CURSOR;
  } else {
    canvas.style.cursor = buildToolCursor(state.activeToolKey);
  }
  const hintElement = document.getElementById('status-hint');
  const elementType = state.elementTypesByKey[state.activeToolKey];
  if (!elementType) {
    hintElement.textContent = GENERAL_TOOL_HINTS[state.activeToolKey] || '';
  } else if (elementType.geometry === 'point') {
    hintElement.textContent = elementType.label + ': click to place';
  } else if (elementType.geometry === 'polygon' && state.shapeMode === 'rectangle') {
    hintElement.textContent = elementType.label + ': click two corners of one edge, then the depth · Shift = track-aligned · Esc cancels';
  } else {
    hintElement.textContent = elementType.label + ': click corners · Enter or double-click finishes · Backspace removes last · Shift = track-aligned 45° steps';
  }
}

export function setActiveTool(toolKey) {
  const state = applicationState;
  state.activeToolKey = toolKey;
  state.draftPoints = [];
  snapIndicator = null;
  updateCursorAndHint();
  notify('tool-changed');
  requestRender();
}

export function setShapeMode(shapeMode) {
  applicationState.shapeMode = shapeMode;
  applicationState.draftPoints = [];
  updateCursorAndHint();
  notify('tool-changed');
  requestRender();
}

export function setActiveLevel(levelKey) {
  const state = applicationState;
  state.activeLevelKey = levelKey;
  state.draftPoints = [];
  state.selectedVertexIndex = null;
  const selectionOnLevel = selectedElements().filter(function isOnLevel(element) { return isElementOnLevel(element, levelKey); });
  if (selectionOnLevel.length !== state.selectedElementIds.length) {
    state.selectedElementIds = selectionOnLevel.map(function getId(element) { return element.id; });
    notify('selection-changed');
  }
  if (state.selectedReferenceElementIds.length) {
    state.selectedReferenceElementIds = [];
    notify('selection-changed');
  }
  notify('level-changed');
  requestRender();
}

// ---- copy, cut and paste --------------------------------------------------------------

function showStatusHint(hintText) {
  document.getElementById('status-hint').textContent = hintText;
}

export function copySelectionToClipboard() {
  // Copies the selected elements; with nothing selected, the existing (grey) element under the pointer.
  const state = applicationState;
  let copiedElements = selectedElements();
  let areReferenceElements = false;
  if (!copiedElements.length && state.pointerWorldPosition) {
    const referenceElement = findElementAt(state.pointerWorldPosition, adoptableReferenceElementsOnLevel(state.activeLevelKey));
    if (referenceElement) {
      copiedElements = [referenceElement];
      areReferenceElements = true;
    }
  }
  if (!copiedElements.length) {
    showStatusHint('Nothing to copy: select elements first, or point at an existing (grey) element.');
    return false;
  }
  copyElementsToClipboard(copiedElements, areReferenceElements);
  const copiedLabel = copiedElements.length === 1
    ? (copiedElements[0].name || elementTypeOf(copiedElements[0]).label)
    : copiedElements.length + ' elements';
  showStatusHint(
    'Copied ' + copiedLabel +
    ' · Ctrl+V pastes on the active level at the same plan position · Ctrl+Shift+V pastes at the pointer'
  );
  return true;
}

export function cutSelectionToClipboard() {
  const selectedIds = applicationState.selectedElementIds.slice();
  if (selectedIds.length && copySelectionToClipboard()) {
    deleteElements(selectedIds);
    requestRender();
  }
}

export function pasteFromClipboard(isPastedAtPointer) {
  const state = applicationState;
  if (!state.clipboard) {
    showStatusHint('Nothing to paste: copy an element first (Ctrl+C).');
    return;
  }
  const pasteableElements = pasteableClipboardElements();
  if (!pasteableElements.length) {
    showStatusHint('The copied elements have types that this project does not use.');
    return;
  }
  for (const pasteableElement of pasteableElements) {
    const blockedMessage = blockedLayerMessage(pasteableElement.element_type);
    if (blockedMessage) {
      showStatusHint(blockedMessage);
      return;
    }
  }
  const targetCenterPoint = isPastedAtPointer && state.pointerWorldPosition ? state.pointerWorldPosition : null;
  const pastedElements = pasteClipboardElements(targetCenterPoint, DUPLICATE_OFFSET_METERS);
  if (pastedElements.length === 1) {
    showStatusHint('Pasted ' + (pastedElements[0].name || elementTypeOf(pastedElements[0]).label) + ' as ' + pastedElements[0].id);
  } else if (pastedElements.length) {
    showStatusHint('Pasted ' + pastedElements.length + ' elements');
  }
  requestRender();
}

function finishDraft() {
  const state = applicationState;
  const elementType = state.elementTypesByKey[state.activeToolKey];
  const draftPoints = state.draftPoints;
  state.draftPoints = [];
  snapIndicator = null;
  if (!elementType) {
    requestRender();
    return;
  }
  const minimumPointCount = elementType.geometry === 'polygon' ? 3 : 2;
  if (draftPoints.length >= minimumPointCount) {
    addElement(elementType.key, draftPoints);
  }
  requestRender();
}

function removeRepeatedLastDraftPoint() {
  const draftPoints = applicationState.draftPoints;
  if (draftPoints.length >= 2) {
    const lastPoint = draftPoints[draftPoints.length - 1];
    const previousPoint = draftPoints[draftPoints.length - 2];
    if (distanceBetween(lastPoint, previousPoint) < 3 * metersPerPixel()) {
      draftPoints.pop();
    }
  }
}

function handleDrawingClick(worldPoint) {
  const state = applicationState;
  const elementType = state.elementTypesByKey[state.activeToolKey];
  if (state.activeToolKey === 'measure') {
    state.draftPoints.push(worldPoint);
    requestRender();
    return;
  }
  if (!elementType) {
    return;
  }
  const blockedMessage = blockedLayerMessage(elementType.key);
  if (blockedMessage) {
    state.draftPoints = [];
    document.getElementById('status-hint').textContent = blockedMessage;
    requestRender();
    return;
  }
  if (elementType.geometry === 'point') {
    addElement(elementType.key, [worldPoint]);
    notify('focus-name-field');
    requestRender();
    return;
  }
  if (elementType.geometry === 'polygon' && state.shapeMode === 'rectangle') {
    if (state.draftPoints.length < 2) {
      state.draftPoints.push(worldPoint);
    } else {
      const rectanglePoints = rectangleFromThreePoints(state.draftPoints[0], state.draftPoints[1], worldPoint);
      state.draftPoints = [];
      if (polygonAreaSquareMeters(rectanglePoints) > 0.5) {
        addElement(elementType.key, rectanglePoints);
      }
    }
    requestRender();
    return;
  }
  if (elementType.geometry === 'polygon' && state.draftPoints.length >= 3 && distanceBetween(worldPoint, state.draftPoints[0]) < 0.01) {
    finishDraft();
    return;
  }
  state.draftPoints.push(worldPoint);
  requestRender();
}

function pointerScreenPosition(pointerEvent) {
  const bounds = canvas.getBoundingClientRect();
  return [pointerEvent.clientX - bounds.left, pointerEvent.clientY - bounds.top];
}

function beginPan(screenPoint) {
  activeDrag = {
    kind: 'pan',
    startScreenPoint: screenPoint,
    startCenterX: applicationState.view.centerX,
    startCenterY: applicationState.view.centerY,
    hasMoved: false,
  };
  canvas.style.cursor = 'grabbing';
}

function handlePointerDown(pointerEvent) {
  const state = applicationState;
  const screenPoint = pointerScreenPosition(pointerEvent);
  const rawWorldPoint = screenToWorld(screenPoint);
  canvas.setPointerCapture(pointerEvent.pointerId);
  if (document.activeElement && document.activeElement !== document.body) {
    document.activeElement.blur();
  }
  if (pointerEvent.button === 1 || pointerEvent.button === 2 || isSpaceKeyDown || state.activeToolKey === 'pan') {
    beginPan(screenPoint);
    return;
  }
  if (pointerEvent.button !== 0) {
    return;
  }
  if (state.comparison.isMoving && state.comparison.layers) {
    activeDrag = {
      kind: 'comparison', startWorldPoint: rawWorldPoint,
      startOffsetX: state.comparison.offsetX, startOffsetY: state.comparison.offsetY, hasMoved: false,
    };
    return;
  }
  if (state.activeToolKey !== 'select') {
    handleDrawingClick(snapWorldPoint(rawWorldPoint, null));
    return;
  }

  if (isRotationHandleAt(rawWorldPoint)) {
    beginRotationDrag(rawWorldPoint);
    canvas.style.cursor = ROTATION_CURSOR;
    requestRender();
    return;
  }
  const currentSelections = selectedElements();
  const hasSelectionModifier = pointerEvent.shiftKey || pointerEvent.altKey;
  if (currentSelections.length === 1 && !hasSelectionModifier && isElementOnLevel(currentSelections[0], state.activeLevelKey)) {
    const currentSelection = currentSelections[0];
    const handle = findHandleAt(rawWorldPoint, currentSelection);
    if (handle) {
      rememberForUndo();
      let vertexIndex = handle.index;
      if (handle.kind === 'midpoint') {
        vertexIndex = handle.index + 1;
        currentSelection.points.splice(vertexIndex, 0, [roundToCentimeter(rawWorldPoint[0]), roundToCentimeter(rawWorldPoint[1])]);
      }
      state.selectedVertexIndex = vertexIndex;
      activeDrag = { kind: 'vertex', elementId: currentSelection.id, vertexIndex: vertexIndex, hasMoved: handle.kind === 'midpoint' };
      requestRender();
      return;
    }
  }
  const hitElement = findElementAt(rawWorldPoint, editableSketchElementsOnLevel(state.activeLevelKey));
  const isHitSelected = Boolean(hitElement) && state.selectedElementIds.indexOf(hitElement.id) >= 0;
  if (pointerEvent.altKey && isHitSelected) {
    // Alt+click takes an element out of the selection.
    state.selectedElementIds = state.selectedElementIds.filter(function isOtherElement(elementId) { return elementId !== hitElement.id; });
    state.selectedVertexIndex = null;
    notify('selection-changed');
    requestRender();
    return;
  }
  if (hitElement && !pointerEvent.altKey) {
    state.selectedContextBuildingIds = [];
    if (pointerEvent.shiftKey && !isHitSelected) {
      // Shift+click adds an element to the selection.
      state.selectedElementIds = state.selectedElementIds.concat([hitElement.id]);
      state.selectedVertexIndex = null;
      notify('selection-changed');
    } else if (!isHitSelected) {
      state.selectedElementId = hitElement.id;
      state.selectedVertexIndex = null;
      notify('selection-changed');
    }
    const originalPointsByElementId = {};
    for (const element of selectedElements()) {
      originalPointsByElementId[element.id] = JSON.parse(JSON.stringify(element.points));
    }
    activeDrag = {
      kind: 'element', startWorldPoint: rawWorldPoint, startScreenPoint: screenPoint,
      originalPointsByElementId: originalPointsByElementId, hasMoved: false,
    };
    requestRender();
    return;
  }
  const referenceHit = state.existingSketch
    ? findElementAt(rawWorldPoint, adoptableReferenceElementsOnLevel(state.activeLevelKey)) : null;
  const isReferenceHitSelected = Boolean(referenceHit) && state.selectedReferenceElementIds.indexOf(referenceHit.id) >= 0;
  if (pointerEvent.altKey && !isReferenceHitSelected) {
    const existingHit = referenceHit;
    if (existingHit && !blockedLayerMessage(existingHit.element_type)) {
      adoptExistingElement(existingHit);
      requestRender();
      return;
    }
  }
  if (state.selectedElementIds.length && !hasSelectionModifier) {
    state.selectedElementId = null;
    state.selectedVertexIndex = null;
    notify('selection-changed');
  }
  beginPan(screenPoint);
  // A press that does not turn into a pan is a click on an existing element or on empty ground.
  const contextBuildingHit = referenceHit ? null : contextBuildingAt(rawWorldPoint);
  activeDrag.referenceClick = {
    elementId: referenceHit ? referenceHit.id : null, contextBuildingId: contextBuildingHit ? contextBuildingHit.osm_id : null,
    isShiftKeyDown: pointerEvent.shiftKey, isAltKeyDown: pointerEvent.altKey,
  };
}

function applyContextBuildingClick(referenceClick) {
  const state = applicationState;
  const selectedIds = state.selectedContextBuildingIds;
  const isAlreadySelected = selectedIds.indexOf(referenceClick.contextBuildingId) >= 0;
  if (referenceClick.isAltKeyDown) {
    if (!isAlreadySelected) {
      return;
    }
    state.selectedContextBuildingIds = selectedIds.filter(function isOtherBuilding(buildingId) { return buildingId !== referenceClick.contextBuildingId; });
  } else if (referenceClick.isShiftKeyDown) {
    if (isAlreadySelected) {
      return;
    }
    state.selectedContextBuildingIds = selectedIds.concat([referenceClick.contextBuildingId]);
  } else {
    state.selectedContextBuildingIds = [referenceClick.contextBuildingId];
  }
  state.selectedReferenceElementIds = [];
  notify('selection-changed');
}

function applyReferenceClick(referenceClick) {
  const state = applicationState;
  if (referenceClick.elementId === null && referenceClick.contextBuildingId !== null) {
    applyContextBuildingClick(referenceClick);
    return;
  }
  if (state.selectedContextBuildingIds.length && !referenceClick.isShiftKeyDown && !referenceClick.isAltKeyDown) {
    state.selectedContextBuildingIds = [];
    if (referenceClick.elementId === null && !state.selectedReferenceElementIds.length) {
      notify('selection-changed');
      return;
    }
  }
  const selectedIds = state.selectedReferenceElementIds;
  const isAlreadySelected = referenceClick.elementId !== null && selectedIds.indexOf(referenceClick.elementId) >= 0;
  if (referenceClick.elementId === null) {
    if (!selectedIds.length || referenceClick.isShiftKeyDown || referenceClick.isAltKeyDown) {
      return;
    }
    state.selectedReferenceElementIds = [];
  } else if (referenceClick.isAltKeyDown) {
    if (!isAlreadySelected) {
      return;
    }
    state.selectedReferenceElementIds = selectedIds.filter(function isOtherElement(elementId) { return elementId !== referenceClick.elementId; });
  } else if (referenceClick.isShiftKeyDown) {
    if (isAlreadySelected) {
      return;
    }
    state.selectedReferenceElementIds = selectedIds.concat([referenceClick.elementId]);
  } else {
    state.selectedReferenceElementIds = [referenceClick.elementId];
  }
  notify('selection-changed');
}

function handlePointerMove(pointerEvent) {
  const state = applicationState;
  const screenPoint = pointerScreenPosition(pointerEvent);
  const rawWorldPoint = screenToWorld(screenPoint);
  isShiftKeyDown = pointerEvent.shiftKey;
  document.getElementById('status-position').textContent =
    'x ' + rawWorldPoint[0].toFixed(1) + ' m, y ' + rawWorldPoint[1].toFixed(1) + ' m';

  if (activeDrag) {
    if (activeDrag.kind === 'pan') {
      const view = state.view;
      const shiftX = (screenPoint[0] - activeDrag.startScreenPoint[0]) / view.pixelsPerMeter;
      const shiftY = (screenPoint[1] - activeDrag.startScreenPoint[1]) / view.pixelsPerMeter;
      const cosine = Math.cos(view.rotationRadians);
      const sine = Math.sin(view.rotationRadians);
      view.centerX = activeDrag.startCenterX - (cosine * shiftX - sine * shiftY);
      view.centerY = activeDrag.startCenterY + (sine * shiftX + cosine * shiftY);
      activeDrag.hasMoved = true;
    } else if (activeDrag.kind === 'comparison') {
      state.comparison.offsetX = activeDrag.startOffsetX + rawWorldPoint[0] - activeDrag.startWorldPoint[0];
      state.comparison.offsetY = activeDrag.startOffsetY + rawWorldPoint[1] - activeDrag.startWorldPoint[1];
      notify('comparison-changed');
    } else if (activeDrag.kind === 'rotation') {
      applyRotationDrag(rawWorldPoint, pointerEvent.shiftKey);
    } else if (activeDrag.kind === 'vertex') {
      const element = findElement(activeDrag.elementId);
      const snappedPoint = snapWorldPoint(rawWorldPoint, element.id);
      element.points[activeDrag.vertexIndex] = [roundToCentimeter(snappedPoint[0]), roundToCentimeter(snappedPoint[1])];
      activeDrag.hasMoved = true;
      notify('geometry-dragged');
    } else if (activeDrag.kind === 'element') {
      const dragDistancePixels = Math.hypot(
        screenPoint[0] - activeDrag.startScreenPoint[0], screenPoint[1] - activeDrag.startScreenPoint[1]
      );
      if (!activeDrag.hasMoved && dragDistancePixels >= DRAG_START_DISTANCE_PIXELS) {
        rememberForUndo();
        activeDrag.hasMoved = true;
      }
      if (activeDrag.hasMoved) {
        const moveX = rawWorldPoint[0] - activeDrag.startWorldPoint[0];
        const moveY = rawWorldPoint[1] - activeDrag.startWorldPoint[1];
        for (const elementId of Object.keys(activeDrag.originalPointsByElementId)) {
          const element = findElement(elementId);
          if (element) {
            element.points = activeDrag.originalPointsByElementId[elementId].map(function movePoint(point) {
              return [roundToCentimeter(point[0] + moveX), roundToCentimeter(point[1] + moveY)];
            });
          }
        }
        notify('geometry-dragged');
      }
    }
    requestRender();
    return;
  }

  if (state.activeToolKey !== 'select' && state.activeToolKey !== 'pan') {
    state.pointerWorldPosition = snapWorldPoint(rawWorldPoint, null);
  } else {
    state.pointerWorldPosition = rawWorldPoint;
    snapIndicator = null;
  }
  const isOverRotationHandle = isRotationHandleAt(rawWorldPoint);
  if (isOverRotationHandle !== isPointerOverRotationHandle) {
    isPointerOverRotationHandle = isOverRotationHandle;
    updateCursorAndHint();
  }
  if (state.draftPoints.length || snapIndicator || state.activeToolKey !== 'select') {
    requestRender();
  }
}

function handlePointerUp(pointerEvent) {
  if (canvas.hasPointerCapture(pointerEvent.pointerId)) {
    canvas.releasePointerCapture(pointerEvent.pointerId);
  }
  if (!activeDrag) {
    return;
  }
  const finishedDrag = activeDrag;
  activeDrag = null;
  snapIndicator = null;
  if (finishedDrag.kind === 'pan' && finishedDrag.referenceClick) {
    const releaseScreenPoint = pointerScreenPosition(pointerEvent);
    const movedPixels = Math.hypot(
      releaseScreenPoint[0] - finishedDrag.startScreenPoint[0], releaseScreenPoint[1] - finishedDrag.startScreenPoint[1]
    );
    if (movedPixels < DRAG_START_DISTANCE_PIXELS) {
      applyReferenceClick(finishedDrag.referenceClick);
    }
  }
  if ((finishedDrag.kind === 'vertex' || finishedDrag.kind === 'element' || finishedDrag.kind === 'rotation') && finishedDrag.hasMoved) {
    markSketchChanged();
    notify('selection-changed');
  } else if (finishedDrag.kind === 'vertex') {
    applicationState.undoStack.pop();
  }
  isPointerOverRotationHandle = isRotationHandleAt(screenToWorld(pointerScreenPosition(pointerEvent)));
  updateCursorAndHint();
  requestRender();
}

function handleDoubleClick() {
  const state = applicationState;
  const elementType = state.elementTypesByKey[state.activeToolKey];
  if (elementType && elementType.geometry !== 'point' && !(elementType.geometry === 'polygon' && state.shapeMode === 'rectangle')) {
    removeRepeatedLastDraftPoint();
    finishDraft();
  }
}

function handleWheel(wheelEvent) {
  wheelEvent.preventDefault();
  const zoomFactor = Math.exp(-wheelEvent.deltaY * 0.0015);
  zoomAtScreenPoint(pointerScreenPosition(wheelEvent), zoomFactor);
}

function isTypingInField(keyboardEvent) {
  const targetTagName = keyboardEvent.target && keyboardEvent.target.tagName;
  return targetTagName === 'INPUT' || targetTagName === 'TEXTAREA' || targetTagName === 'SELECT';
}

function stepLevel(direction) {
  const orderedLevels = levelsFromTopToBottom();
  const activeIndex = orderedLevels.findIndex(function isActive(level) { return level.key === applicationState.activeLevelKey; });
  const targetIndex = Math.max(0, Math.min(orderedLevels.length - 1, activeIndex + direction));
  setActiveLevel(orderedLevels[targetIndex].key);
}

function moveSelectionByLevels(direction) {
  // Puts the selected elements one level higher (direction -1) or lower (+1) and follows them there.
  const state = applicationState;
  const orderedLevels = levelsFromTopToBottom();
  const movableElements = selectedElements().filter(function hasOwnLevel(element) {
    return !elementAppliesToAllLevels(element) && isElementOnLevel(element, state.activeLevelKey);
  });
  if (!movableElements.length) {
    showStatusHint('Select elements first to move them to another level (Shift+↑ / Shift+↓ alone change the level shown).');
    return;
  }
  const activeIndex = orderedLevels.findIndex(function isActive(level) { return level.key === state.activeLevelKey; });
  const targetIndex = activeIndex + direction;
  if (targetIndex < 0 || targetIndex >= orderedLevels.length) {
    showStatusHint('There is no level ' + (direction < 0 ? 'above ' : 'below ') + orderedLevels[activeIndex].label + '.');
    return;
  }
  const targetLevel = orderedLevels[targetIndex];
  rememberForUndo();
  for (const element of movableElements) {
    element.level_key = targetLevel.key;
  }
  state.selectedElementIds = movableElements.map(function getId(element) { return element.id; });
  markSketchChanged();
  setActiveLevel(targetLevel.key);
  notify('selection-changed');
  const movedLabel = movableElements.length === 1
    ? (movableElements[0].name || elementTypeOf(movableElements[0]).label) : movableElements.length + ' elements';
  showStatusHint('Moved ' + movedLabel + ' to level ' + targetLevel.label);
}

function handleKeyDown(keyboardEvent) {
  const state = applicationState;
  if (keyboardEvent.key === 'Shift') {
    isShiftKeyDown = true;
  }
  if (isTypingInField(keyboardEvent)) {
    if (keyboardEvent.key === 'Escape') {
      keyboardEvent.target.blur();
    }
    return;
  }
  const hasCommandModifier = keyboardEvent.ctrlKey || keyboardEvent.metaKey;
  const pressedKey = keyboardEvent.key.length === 1 ? keyboardEvent.key.toUpperCase() : keyboardEvent.key;

  if (keyboardEvent.shiftKey && !keyboardEvent.altKey && (pressedKey === 'ArrowUp' || pressedKey === 'ArrowDown')) {
    // Shift+arrow shows the level above / below; with Ctrl the selected elements go there too.
    keyboardEvent.preventDefault();
    const direction = pressedKey === 'ArrowUp' ? -1 : 1;
    if (hasCommandModifier) {
      moveSelectionByLevels(direction);
    } else {
      stepLevel(direction);
    }
    return;
  }

  if (hasCommandModifier && pressedKey === 'Z') {
    keyboardEvent.preventDefault();
    if (keyboardEvent.shiftKey) { redo(); } else { undo(); }
    requestRender();
    return;
  }
  if (hasCommandModifier && pressedKey === 'Y') {
    keyboardEvent.preventDefault();
    redo();
    requestRender();
    return;
  }
  if (hasCommandModifier && pressedKey === 'S') {
    keyboardEvent.preventDefault();
    notify('save-requested');
    return;
  }
  if (hasCommandModifier && pressedKey === 'D') {
    keyboardEvent.preventDefault();
    if (state.selectedElementIds.length) {
      duplicateElements(state.selectedElementIds.slice(), DUPLICATE_OFFSET_METERS);
      requestRender();
    }
    return;
  }
  if (hasCommandModifier && pressedKey === 'A') {
    keyboardEvent.preventDefault();
    state.selectedElementIds = editableSketchElementsOnLevel(state.activeLevelKey).map(function getId(element) { return element.id; });
    state.selectedVertexIndex = null;
    notify('selection-changed');
    requestRender();
    return;
  }
  if (hasCommandModifier && pressedKey === 'C') {
    if (copySelectionToClipboard()) {
      keyboardEvent.preventDefault();
    }
    return;
  }
  if (hasCommandModifier && pressedKey === 'X') {
    keyboardEvent.preventDefault();
    cutSelectionToClipboard();
    return;
  }
  if (hasCommandModifier && pressedKey === 'V') {
    keyboardEvent.preventDefault();
    pasteFromClipboard(keyboardEvent.shiftKey);
    return;
  }
  if (hasCommandModifier || keyboardEvent.altKey) {
    return;
  }
  if (pressedKey === ' ') {
    keyboardEvent.preventDefault();
    isSpaceKeyDown = true;
    updateCursorAndHint();
    return;
  }
  if (pressedKey === 'Escape') {
    if (state.draftPoints.length) {
      state.draftPoints = [];
      snapIndicator = null;
      requestRender();
    } else {
      setActiveTool('select');
    }
    return;
  }
  if (pressedKey === 'Enter') {
    if (state.activeToolKey !== 'measure') {
      finishDraft();
    }
    return;
  }
  if (pressedKey === 'Backspace' && state.draftPoints.length) {
    keyboardEvent.preventDefault();
    state.draftPoints.pop();
    requestRender();
    return;
  }
  if (pressedKey === 'Delete' || pressedKey === 'Backspace') {
    if (!state.selectedElementIds.length && state.selectedReferenceElementIds.length) {
      keyboardEvent.preventDefault();
      setExistingElementsDemolished(state.selectedReferenceElementIds.slice(), true);
      requestRender();
      return;
    }
    if (!state.selectedElementIds.length && state.selectedContextBuildingIds.length) {
      keyboardEvent.preventDefault();
      setContextBuildingsDemolished(state.selectedContextBuildingIds.slice(), true);
      requestRender();
      return;
    }
    if (state.selectedElementIds.length > 1) {
      keyboardEvent.preventDefault();
      deleteElements(state.selectedElementIds.slice());
      requestRender();
      return;
    }
    const currentSelection = selectedElement();
    if (!currentSelection) {
      return;
    }
    keyboardEvent.preventDefault();
    const elementType = elementTypeOf(currentSelection);
    const minimumPointCount = elementType.geometry === 'polygon' ? 3 : 2;
    if (state.selectedVertexIndex !== null && elementType.geometry !== 'point' && currentSelection.points.length > minimumPointCount) {
      rememberForUndo();
      currentSelection.points.splice(state.selectedVertexIndex, 1);
      state.selectedVertexIndex = null;
      markSketchChanged();
      notify('selection-changed');
    } else {
      deleteElement(currentSelection.id);
    }
    requestRender();
    return;
  }
  if (pressedKey === 'PageUp') { keyboardEvent.preventDefault(); stepLevel(-1); return; }
  if (pressedKey === 'PageDown') { keyboardEvent.preventDefault(); stepLevel(1); return; }
  if (pressedKey === 'S') { setActiveTool('select'); return; }
  if (pressedKey === 'H') { setActiveTool('pan'); return; }
  if (pressedKey === 'U') { setActiveTool('measure'); return; }
  if (pressedKey === 'R') { setShapeMode(state.shapeMode === 'rectangle' ? 'polygon' : 'rectangle'); return; }
  for (const elementType of state.protocol.element_types) {
    if (elementType.shortcut === pressedKey) {
      setActiveTool(elementType.key);
      return;
    }
  }
}

function handleKeyUp(keyboardEvent) {
  if (keyboardEvent.key === 'Shift') {
    isShiftKeyDown = false;
  }
  if (keyboardEvent.key === ' ') {
    isSpaceKeyDown = false;
    updateCursorAndHint();
  }
}

export function initializeCanvasView() {
  canvas = document.getElementById('plan-canvas');
  context = canvas.getContext('2d');
  canvas.addEventListener('pointerdown', handlePointerDown);
  canvas.addEventListener('pointermove', handlePointerMove);
  canvas.addEventListener('pointerup', handlePointerUp);
  canvas.addEventListener('pointercancel', handlePointerUp);
  canvas.addEventListener('dblclick', handleDoubleClick);
  canvas.addEventListener('wheel', handleWheel, { passive: false });
  canvas.addEventListener('contextmenu', function preventMenu(mouseEvent) { mouseEvent.preventDefault(); });
  window.addEventListener('keydown', handleKeyDown);
  window.addEventListener('keyup', handleKeyUp);
  window.addEventListener('resize', requestRender);
  subscribe('sketch-changed', requestRender);
  subscribe('selection-changed', requestRender);
  subscribe('layers-changed', function onLayersChanged() {
    releaseSelectionOnHiddenOrLockedLayer();
    requestRender();
  });
  subscribe('comparison-changed', requestRender);
  subscribe('evaluation-changed', requestRender);
  subscribe('sketch-loaded', requestRender);
  updateCursorAndHint();
  fitView();
}
