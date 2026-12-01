// 3D preview. Diagram mode: the same solids the USD builder writes, extruded with three.js as coloured blocks.
// Literal mode: buildings as their templates, and platforms, drop-offs, passages and parks as detailed models.
// Sun shadows are drawn once into a shadow map and kept until the model changes; glass and metal reflect the sky.
// The Layers panel and the per-type switches apply here too, and elements can be selected by clicking.

import * as THREE from 'three';
import { OrbitControls } from './vendor/OrbitControls.js';
import {
  applicationState, projectFileUrl, subscribe, notify, findElement, isElementLayerVisible, isElementLayerLocked,
  isContextBuildingDemolished,
} from './state.js';

const CONTEXT_BUILDING_DEFAULT_HEIGHT_METERS = 18;
const CONTEXT_BUILDING_COLOR = 0xd9d5cc;
const SELECTED_CONTEXT_BUILDING_COLOR = 0xffd400;
const EXISTING_TINT_COLOR = new THREE.Color(0x9a9da3);
const EXISTING_TINT_STRENGTH = 0.55;
const ROOF_ELEMENT_TYPES = ['canopy'];
const SELECTION_GLOW_COLOR = 0xb36b00;
const REFERENCE_SELECTION_GLOW_COLOR = 0xa01810;
const CLICK_MOVE_LIMIT_PIXELS = 4;
const COPLANAR_LIFT_STEP_COUNT = 9;
const COPLANAR_LIFT_STEP_METERS = 0.03;
// Element types that have a literal model of their own (station_toolkit/site_details.py).
const DETAILED_ELEMENT_TYPES = ['platform', 'dropoff', 'passage', 'green'];
const DISPLAY_MODE_STORAGE_KEY = 'station_app_three_display_mode';
const BLOCK_ROUGHNESS = 0.9;
const SKY_TOP_COLOR = 0x9cc0ee;
const SKY_HORIZON_COLOR = 0xf2f5f8;
const SKY_GROUND_COLOR = 0x8c8a84;
const SKY_LIGHT_INTENSITY = 0.45;
const SUN_LIGHT_INTENSITY = 2.6;
// Sun shadows: one map over a square of this half side around the site centre, drawn again only when the model changes.
const SHADOW_AREA_HALF_SIDE_METERS = 1100;
const SHADOW_MAP_SIZE_PIXELS = 8192;
const SHADOW_REFRESH_INTERVAL_MILLISECONDS = 2000;
const SUN_DISTANCE_METERS = 3000;
// Plan width the start view and the shadowed area are laid out for; a site with a larger fit_view_width_meters scales them up.
const DEFAULT_SITE_WIDTH_METERS = 1150;
// Direction from the site to the sun (from the south-east, across the usual viewing direction, so that shadows show).
const SUN_DIRECTION = new THREE.Vector3(900, -700, 900).normalize();
const GROUND_SHADOW_STRENGTH = 0.42;
const SHADOWS_STORAGE_KEY = 'station_app_three_shadows';

let renderer = null;
let scene = null;
let camera = null;
let controls = null;
let container = null;
let modelGroup = null;
let contextGroup = null;
let contextRoadGroup = null;
let existingGroup = null;
let proposalGroup = null;
let groundMesh = null;
let isAnimating = false;
let hasBuiltContext = false;
let contextBuildingMaterial = null;
let selectedContextBuildingMaterial = null;
let pointerDownPosition = null;
let rebuildSequenceNumber = 0;
const templateBatchPromisesByKey = {};
const detailModelPromisesByKey = {};
let displayMode = 'literal';
let sunLight = null;
let groundShadowMesh = null;
let lastShadowRefreshTimeMilliseconds = 0;

function shapeFromRings(exterior, interiors) {
  const shape = new THREE.Shape();
  for (let pointIndex = 0; pointIndex < exterior.length; pointIndex += 1) {
    if (pointIndex === 0) {
      shape.moveTo(exterior[pointIndex][0], exterior[pointIndex][1]);
    } else {
      shape.lineTo(exterior[pointIndex][0], exterior[pointIndex][1]);
    }
  }
  shape.closePath();
  for (const interior of interiors || []) {
    const hole = new THREE.Path();
    for (let pointIndex = 0; pointIndex < interior.length; pointIndex += 1) {
      if (pointIndex === 0) {
        hole.moveTo(interior[pointIndex][0], interior[pointIndex][1]);
      } else {
        hole.lineTo(interior[pointIndex][0], interior[pointIndex][1]);
      }
    }
    hole.closePath();
    shape.holes.push(hole);
  }
  return shape;
}

function createPrismMesh(exterior, interiors, bottomElevationMeters, topElevationMeters, material) {
  const heightMeters = Math.max(topElevationMeters - bottomElevationMeters, 0.05);
  const geometry = new THREE.ExtrudeGeometry(shapeFromRings(exterior, interiors), { depth: heightMeters, bevelEnabled: false });
  const mesh = new THREE.Mesh(geometry, material);
  mesh.position.z = bottomElevationMeters;
  setShadowRoles(mesh);
  return mesh;
}

function createSurfaceMaterial(color, opacity, roughness, metalness) {
  // Roughness and metalness set how sharply the surface reflects the sky.
  const isTransparent = opacity < 1;
  return new THREE.MeshStandardMaterial({
    color: color, transparent: isTransparent, opacity: opacity, depthWrite: !isTransparent, roughness: roughness, metalness: metalness,
    // The shadow map is drawn from the faces turned away from the sun, which keeps lit faces free of shadow stripes.
    shadowSide: THREE.BackSide,
  });
}

function setShadowRoles(mesh) {
  // See-through stand-in blocks cast no shadow; glass does (a glazed tower shades the ground).
  mesh.castShadow = !(mesh.material.transparent && mesh.material.opacity <= 0.3);
  mesh.receiveShadow = true;
}

function requestShadowUpdate() {
  if (renderer) {
    renderer.shadowMap.needsUpdate = true;
  }
}

function createSkyTexture() {
  // A small picture of the whole sky (light at the horizon, blue above, grey below) for the sky light and the reflections.
  const rowCount = 64;
  const columnCount = 128;
  const pixelBytes = new Uint8Array(4 * rowCount * columnCount);
  const topColor = new THREE.Color(SKY_TOP_COLOR);
  const horizonColor = new THREE.Color(SKY_HORIZON_COLOR);
  const groundColor = new THREE.Color(SKY_GROUND_COLOR);
  const rowColor = new THREE.Color();
  for (let rowIndex = 0; rowIndex < rowCount; rowIndex += 1) {
    // Row 0 looks straight down, the last row straight up.
    const heightFraction = (rowIndex + 0.5) / rowCount * 2 - 1;
    if (heightFraction >= 0) {
      rowColor.lerpColors(horizonColor, topColor, Math.sqrt(heightFraction));
    } else {
      rowColor.lerpColors(horizonColor, groundColor, Math.min(1, -heightFraction * 4));
    }
    for (let columnIndex = 0; columnIndex < columnCount; columnIndex += 1) {
      const byteIndex = 4 * (rowIndex * columnCount + columnIndex);
      pixelBytes[byteIndex] = Math.round(rowColor.r * 255);
      pixelBytes[byteIndex + 1] = Math.round(rowColor.g * 255);
      pixelBytes[byteIndex + 2] = Math.round(rowColor.b * 255);
      pixelBytes[byteIndex + 3] = 255;
    }
  }
  const skyTexture = new THREE.DataTexture(pixelBytes, columnCount, rowCount, THREE.RGBAFormat);
  skyTexture.mapping = THREE.EquirectangularReflectionMapping;
  skyTexture.magFilter = THREE.LinearFilter;
  skyTexture.minFilter = THREE.LinearFilter;
  skyTexture.needsUpdate = true;
  return skyTexture;
}

function disposeGroupChildren(group) {
  while (group.children.length) {
    const child = group.children.pop();
    if (child.geometry && !child.userData.hasSharedGeometry) {
      child.geometry.dispose();
    }
    if (child.material) {
      child.material.dispose();
    }
  }
}

function buildContext() {
  const state = applicationState;
  if (hasBuiltContext || !state.siteLayers) {
    return;
  }
  hasBuiltContext = true;
  const extent = state.aerialExtent;
  if (extent) {
    const groundGeometry = new THREE.PlaneGeometry(extent.east - extent.west, extent.north - extent.south);
    const groundTexture = new THREE.TextureLoader().load(projectFileUrl('data/aerial/' + applicationState.project.site_key + '.jpg'));
    groundTexture.colorSpace = THREE.SRGBColorSpace;
    groundTexture.anisotropy = 8;
    groundMesh = new THREE.Mesh(groundGeometry, new THREE.MeshBasicMaterial({ map: groundTexture }));
    groundMesh.position.set((extent.east + extent.west) / 2, (extent.north + extent.south) / 2, -0.05);
    scene.add(groundMesh);
    // The photo keeps its own brightness; a clear sheet just above it shows only the shadows that fall on the ground.
    groundShadowMesh = new THREE.Mesh(groundGeometry, new THREE.ShadowMaterial({ opacity: GROUND_SHADOW_STRENGTH, depthWrite: false }));
    groundShadowMesh.position.set((extent.east + extent.west) / 2, (extent.north + extent.south) / 2, 0.03);
    groundShadowMesh.receiveShadow = true;
    scene.add(groundShadowMesh);
  }

  contextBuildingMaterial = createSurfaceMaterial(new THREE.Color(CONTEXT_BUILDING_COLOR), 1, BLOCK_ROUGHNESS, 0);
  selectedContextBuildingMaterial = createSurfaceMaterial(new THREE.Color(SELECTED_CONTEXT_BUILDING_COLOR), 1, BLOCK_ROUGHNESS, 0);
  for (const building of state.siteLayers.layers.buildings) {
    if (building.is_station_building || building.is_building_part) {
      continue;
    }
    const heightMeters = building.height_meters || CONTEXT_BUILDING_DEFAULT_HEIGHT_METERS;
    const closedExterior = building.exterior.slice(0, -1);
    const interiors = (building.interiors || []).map(function dropClosingPoint(interior) { return interior.slice(0, -1); });
    const buildingMesh = createPrismMesh(closedExterior, interiors, 0, heightMeters, contextBuildingMaterial);
    buildingMesh.userData.contextBuildingId = building.osm_id;
    contextGroup.add(buildingMesh);
  }
  loadLandmarks();
  loadRoads();
}

function loadRoads() {
  // Existing roads with the ramps and decks of the interchanges (data/roads/ of the project).
  const roadModel = applicationState.roadModel;
  if (!roadModel) {
    return;
  }
  fetch(projectFileUrl('data/roads/' + roadModel.mesh_file)).then(function readBuffer(response) {
    if (!response.ok) {
      throw new Error('road mesh request failed: ' + response.status);
    }
    return response.arrayBuffer();
  }).then(function showRoads(buffer) {
    for (const batch of parseModelMesh(buffer).batches) {
      const material = createSurfaceMaterial(new THREE.Color(batch.color), 1, batch.roughness, batch.metalness);
      // Parapets and walls are single sheets, seen from both sides.
      material.side = THREE.DoubleSide;
      material.shadowSide = THREE.DoubleSide;
      const mesh = new THREE.Mesh(batch.geometry, material);
      setShadowRoles(mesh);
      contextRoadGroup.add(mesh);
    }
    requestShadowUpdate();
  }).catch(function reportFailedRoads(loadError) {
    console.warn(loadError.message);
  });
}

function loadLandmarks() {
  // Detailed models of existing buildings (data/landmarks/ of the project) take the place of their plain blocks.
  const landmarkDirectoryUrl = projectFileUrl('data/landmarks/');
  for (const landmark of applicationState.landmarks) {
    addLandmark(landmark, landmarkDirectoryUrl);
  }
}

function addLandmark(landmark, landmarkDirectoryUrl) {
  fetch(landmarkDirectoryUrl + landmark.mesh_file).then(function readBuffer(response) {
    if (!response.ok) {
      throw new Error('landmark mesh request failed: ' + response.status);
    }
    return response.arrayBuffer();
  }).then(function showLandmark(buffer) {
    const replacedBuildingIds = landmark.replaced_context_building_ids || [];
    for (const blockMesh of contextGroup.children.slice()) {
      if (!blockMesh.userData.isLandmark && replacedBuildingIds.indexOf(blockMesh.userData.contextBuildingId) >= 0) {
        contextGroup.remove(blockMesh);
        blockMesh.geometry.dispose();
      }
    }
    for (const batch of parseModelMesh(buffer).batches) {
      const material = createSurfaceMaterial(
        new THREE.Color(batch.color), batch.opacity < 1 ? Math.max(batch.opacity, 0.35) : 1, batch.roughness, batch.metalness
      );
      const mesh = new THREE.Mesh(batch.geometry, material);
      setShadowRoles(mesh);
      mesh.position.set(landmark.site_position_meters[0], landmark.site_position_meters[1], 0);
      // A click selects the city building the model stands for, so it can be marked as demolished like any other.
      mesh.userData.contextBuildingId = replacedBuildingIds.length ? replacedBuildingIds[0] : 'landmark/' + landmark.key;
      mesh.userData.isLandmark = true;
      mesh.userData.landmarkMaterial = material;
      contextGroup.add(mesh);
    }
    applyContextBuildingState();
    requestShadowUpdate();
  }).catch(function reportFailedLandmark(loadError) {
    console.warn(loadError.message);
  });
}

function elementMeshes() {
  return existingGroup.children.concat(proposalGroup.children);
}

function isReferenceMesh(mesh) {
  // The surveyed station shown under a proposal: visible as a layer, but not part of the open sketch.
  return mesh.userData.origin === 'existing' && Boolean(applicationState.existingSketch);
}

function parseModelMesh(buffer) {
  // Binary layout: uint32 header length, JSON header, float32 triangle corners (see placement.py and site_details.py).
  const headerLength = new DataView(buffer).getUint32(0, true);
  const header = JSON.parse(new TextDecoder().decode(new Uint8Array(buffer, 4, headerLength)));
  const cornerCoordinates = new Float32Array(buffer, 4 + headerLength);
  const batches = header.batches.map(function toGeometryBatch(batch) {
    const geometry = new THREE.BufferGeometry();
    geometry.setAttribute('position', new THREE.BufferAttribute(
      cornerCoordinates.subarray(batch.float_offset, batch.float_offset + batch.float_count), 3
    ));
    geometry.computeVertexNormals();
    return {
      geometry: geometry, color: batch.color, opacity: batch.opacity, emissiveStrength: batch.emissive_strength,
      roughness: batch.roughness === undefined ? BLOCK_ROUGHNESS : batch.roughness,
      metalness: batch.metallic === undefined ? 0 : batch.metallic,
      isRoofPart: Boolean(batch.is_roof),
    };
  });
  return { header: header, batches: batches };
}

function parseTemplateMesh(buffer) {
  return parseModelMesh(buffer).batches;
}

function isPointInsideRing(point, ring) {
  let isInside = false;
  for (let pointIndex = 0, previousIndex = ring.length - 1; pointIndex < ring.length; previousIndex = pointIndex, pointIndex += 1) {
    const current = ring[pointIndex];
    const previous = ring[previousIndex];
    const crossesLevel = (current[1] > point[1]) !== (previous[1] > point[1]);
    if (crossesLevel && point[0] < (previous[0] - current[0]) * (point[1] - current[1]) / (previous[1] - current[1]) + current[0]) {
      isInside = !isInside;
    }
  }
  return isInside;
}

function isUnderStationShell(solid, shellSolids) {
  // True when the middle of the element lies under a station roof that has a literal model of its own.
  const exterior = solid.polygons.length ? solid.polygons[0].exterior : [];
  if (!exterior.length) {
    return false;
  }
  const middle = [0, 0];
  for (const point of exterior) {
    middle[0] += point[0] / exterior.length;
    middle[1] += point[1] / exterior.length;
  }
  return shellSolids.some(function coversMiddle(shellSolid) {
    return shellSolid.polygons.some(function containsMiddle(polygon) { return isPointInsideRing(middle, polygon.exterior); });
  });
}

function hallPolygonsUnderShell(shellSolid, solids) {
  // The station house under an oval station roof: the concourse elements above the ground whose middle lies under it.
  let hallPolygons = [];
  for (const solid of solids) {
    if (solid.element_type === 'concourse' && solid.bottom_elevation_meters > 0 && isUnderStationShell(solid, [shellSolid])) {
      hallPolygons = hallPolygons.concat(solid.polygons);
    }
  }
  return hallPolygons;
}

function trackDirectionUnderShell(shellSolid, solids) {
  // Direction of the platforms under an oval station roof in degrees (the longest platform edge), or null without platforms.
  let longestEdgeLength = 0;
  let directionDegrees = null;
  for (const solid of solids) {
    if (solid.element_type !== 'platform' || !isUnderStationShell(solid, [shellSolid])) {
      continue;
    }
    const exterior = solid.polygons[0].exterior;
    for (let pointIndex = 0; pointIndex < exterior.length; pointIndex += 1) {
      const start = exterior[pointIndex];
      const end = exterior[(pointIndex + 1) % exterior.length];
      const edgeLength = Math.hypot(end[0] - start[0], end[1] - start[1]);
      if (edgeLength > longestEdgeLength) {
        longestEdgeLength = edgeLength;
        directionDegrees = Math.round(Math.atan2(end[1] - start[1], end[0] - start[0]) * 180 / Math.PI * 100) / 100;
      }
    }
  }
  return directionDegrees;
}

function loadDetailModel(solid, isUnderRoof, hallPolygons, trackDirectionDegrees) {
  // Literal model of a platform, drop-off, passage, park or station shell: { batches, placement } with the place of
  // the model in the plan.
  const request = {
    literal_model: solid.literal_model || null,
    base_elevation_meters: solid.bottom_elevation_meters,
    is_under_roof: Boolean(isUnderRoof),
    hall_polygons: hallPolygons || null,
    track_direction_degrees: trackDirectionDegrees === undefined ? null : trackDirectionDegrees,
    element_type: solid.element_type,
    id: solid.id,
    polygons: solid.polygons,
    center_line: solid.center_line || null,
    width_meters: solid.width_meters || null,
    height_meters: Math.round((solid.top_elevation_meters - solid.bottom_elevation_meters) * 100) / 100,
  };
  const cacheKey = JSON.stringify(request);
  if (!detailModelPromisesByKey[cacheKey]) {
    detailModelPromisesByKey[cacheKey] = fetch('/api/site_detail_mesh', {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, body: cacheKey,
    }).then(function readBuffer(response) {
      if (!response.ok) {
        throw new Error('detail model request failed: ' + response.status + ' (restart app.bat if the server is older than this page)');
      }
      return response.arrayBuffer();
    }).then(function toModel(buffer) {
      const parsedMesh = parseModelMesh(buffer);
      return {
        batches: parsedMesh.batches,
        placement: {
          center_x: parsedMesh.header.center_x, center_y: parsedMesh.header.center_y,
          rotation_degrees: parsedMesh.header.rotation_degrees,
        },
      };
    });
    detailModelPromisesByKey[cacheKey].catch(function forgetFailedRequest() {
      delete detailModelPromisesByKey[cacheKey];
    });
  }
  return detailModelPromisesByKey[cacheKey];
}

function loadTemplateBatches(template) {
  // The outline is sent when parts of it lie outside the template rectangle (infill modules), or when the template
  // takes the outline as its floor plate.
  const outlineText = (template.local_outline || []).map(function joinCoordinates(point) {
    return point[0].toFixed(2) + ',' + point[1].toFixed(2);
  }).join(';');
  const cacheKey = [
    template.template_key, template.width_meters, template.depth_meters, template.floor_count, template.random_seed, outlineText,
  ].join('|');
  if (!templateBatchPromisesByKey[cacheKey]) {
    const query = new URLSearchParams({
      template_key: template.template_key,
      width_meters: String(template.width_meters),
      depth_meters: String(template.depth_meters),
      floor_count: String(template.floor_count),
      random_seed: String(template.random_seed),
      outline: outlineText,
    });
    templateBatchPromisesByKey[cacheKey] = fetch('/api/template_mesh?' + query.toString()).then(function readBuffer(response) {
      if (!response.ok) {
        throw new Error('template mesh request failed: ' + response.status);
      }
      return response.arrayBuffer();
    }).then(parseTemplateMesh);
    templateBatchPromisesByKey[cacheKey].catch(function forgetFailedRequest() {
      delete templateBatchPromisesByKey[cacheKey];
    });
  }
  return templateBatchPromisesByKey[cacheKey];
}

function loadTemplateModel(solid) {
  return loadTemplateBatches(solid.template).then(function toModel(batches) {
    return { batches: batches, placement: solid.template };
  });
}

function addModelledSolid(solid, group, sequenceNumber, modelPromise) {
  // A see-through block stands in until the model (building template or literal site model) has arrived.
  const placeholderMeshes = [];
  for (const polygon of solid.polygons) {
    const placeholderMaterial = createSurfaceMaterial(new THREE.Color(solid.color), 0.3, BLOCK_ROUGHNESS, 0);
    const placeholderMesh = createPrismMesh(
      polygon.exterior, polygon.interiors, solid.bottom_elevation_meters, solid.top_elevation_meters, placeholderMaterial
    );
    setShadowRoles(placeholderMesh);
    placeholderMesh.userData.elementType = solid.element_type;
    placeholderMesh.userData.elementId = solid.id;
    placeholderMesh.userData.origin = solid.origin;
    group.add(placeholderMesh);
    placeholderMeshes.push(placeholderMesh);
  }
  modelPromise.then(function showModel(model) {
    if (sequenceNumber !== rebuildSequenceNumber) {
      return;
    }
    const batches = model.batches;
    for (const placeholderMesh of placeholderMeshes) {
      group.remove(placeholderMesh);
      placeholderMesh.geometry.dispose();
      placeholderMesh.material.dispose();
    }
    for (const batch of batches) {
      const isTransparent = batch.opacity < 1;
      const color = new THREE.Color(batch.color);
      const material = createSurfaceMaterial(color, isTransparent ? Math.max(batch.opacity, 0.35) : 1, batch.roughness, batch.metalness);
      const mesh = new THREE.Mesh(batch.geometry, material);
      setShadowRoles(mesh);
      mesh.position.set(model.placement.center_x, model.placement.center_y, solid.bottom_elevation_meters);
      mesh.rotation.z = model.placement.rotation_degrees * Math.PI / 180;
      mesh.userData.isRoofPart = batch.isRoofPart;
      mesh.userData.elementType = solid.element_type;
      mesh.userData.elementId = solid.id;
      mesh.userData.origin = solid.origin;
      mesh.userData.hasSharedGeometry = true;
      mesh.userData.baseGlowColor = batch.emissiveStrength > 0 ? color.clone().multiplyScalar(batch.emissiveStrength * 0.6).getHex() : 0x000000;
      group.add(mesh);
    }
    applyVisibilityOptions();
    applySelectionHighlight();
  }).catch(function keepPlaceholder(loadError) {
    console.warn(loadError.message);
  });
}

export function rebuildSolids() {
  if (!scene) {
    return;
  }
  rebuildSequenceNumber += 1;
  const state = applicationState;
  disposeGroupChildren(existingGroup);
  disposeGroupChildren(proposalGroup);
  const solids = state.evaluation ? state.evaluation.solids : [];
  const shellSolids = solids.filter(function hasShellModel(solid) { return Boolean(solid.literal_model); });
  const isProposalSketch = Boolean(state.existingSketch);
  let blockCount = 0;
  for (const solid of solids) {
    const isExisting = solid.origin === 'existing';
    const isLiteral = displayMode === 'literal';
    if (isLiteral && solid.template) {
      addModelledSolid(solid, isExisting ? existingGroup : proposalGroup, rebuildSequenceNumber, loadTemplateModel(solid));
      continue;
    }
    if (isLiteral && (solid.literal_model || DETAILED_ELEMENT_TYPES.indexOf(solid.element_type) >= 0)) {
      const isUnderRoof = solid.element_type === 'platform' && isUnderStationShell(solid, shellSolids);
      const hallPolygons = solid.literal_model ? hallPolygonsUnderShell(solid, solids) : null;
      const trackDirectionDegrees = solid.literal_model ? trackDirectionUnderShell(solid, solids) : null;
      addModelledSolid(
        solid, isExisting ? existingGroup : proposalGroup, rebuildSequenceNumber,
        loadDetailModel(solid, isUnderRoof, hallPolygons, trackDirectionDegrees)
      );
      continue;
    }
    const color = new THREE.Color(solid.color);
    if (isExisting && isProposalSketch) {
      color.lerp(EXISTING_TINT_COLOR, EXISTING_TINT_STRENGTH);
    }
    // Blocks that overlap often end at the same height; a small lift that differs from block to block keeps
    // their faces out of one plane, so they do not flicker.
    blockCount += 1;
    const liftMeters = (blockCount % COPLANAR_LIFT_STEP_COUNT) * COPLANAR_LIFT_STEP_METERS;
    for (const polygon of solid.polygons) {
      const material = createSurfaceMaterial(color, solid.opacity, BLOCK_ROUGHNESS, 0);
      const mesh = createPrismMesh(
        polygon.exterior, polygon.interiors, solid.bottom_elevation_meters, solid.top_elevation_meters + liftMeters, material
      );
      mesh.userData.elementType = solid.element_type;
      mesh.userData.elementId = solid.id;
      mesh.userData.origin = solid.origin;
      (isExisting ? existingGroup : proposalGroup).add(mesh);
    }
  }
  applyVisibilityOptions();
  applySelectionHighlight();
}

function applyVisibilityOptions() {
  if (!scene) {
    return;
  }
  const state = applicationState;
  const showRoofs = document.getElementById('three-show-roof').checked;
  contextGroup.visible = Boolean(state.visibility.contextBuildings);
  if (contextRoadGroup.visible !== Boolean(state.visibility.contextRoads)) {
    contextRoadGroup.visible = Boolean(state.visibility.contextRoads);
    requestShadowUpdate();
  }
  if (groundMesh) {
    groundMesh.visible = Boolean(state.visibility.aerial);
    groundShadowMesh.visible = groundMesh.visible && sunLight.castShadow;
  }
  for (const mesh of elementMeshes()) {
    const isOnVisibleLayer = isElementLayerVisible({ element_type: mesh.userData.elementType }, isReferenceMesh(mesh));
    const isHiddenRoof = (ROOF_ELEMENT_TYPES.indexOf(mesh.userData.elementType) >= 0 || mesh.userData.isRoofPart) && !showRoofs;
    mesh.visible = isOnVisibleLayer && !isHiddenRoof;
  }
  requestShadowUpdate();
}

function applyContextBuildingState() {
  // City buildings the sketch removes are hidden; selected ones are shown in yellow.
  const state = applicationState;
  const canBeDemolished = Boolean(state.sketch) && state.sketch.sketch_role !== 'existing_survey';
  for (const mesh of contextGroup.children) {
    const buildingId = mesh.userData.contextBuildingId;
    const isShown = !(canBeDemolished && isContextBuildingDemolished(buildingId));
    const material = state.selectedContextBuildingIds.indexOf(buildingId) >= 0
      ? selectedContextBuildingMaterial : (mesh.userData.landmarkMaterial || contextBuildingMaterial);
    if (mesh.visible !== isShown || mesh.material !== material) {
      requestShadowUpdate();
    }
    mesh.visible = isShown;
    mesh.material = material;
  }
}

function applySelectionHighlight() {
  if (!scene) {
    return;
  }
  const state = applicationState;
  applyContextBuildingState();
  for (const mesh of elementMeshes()) {
    let glowColor = mesh.userData.baseGlowColor || 0x000000;
    if (isReferenceMesh(mesh)) {
      if (state.selectedReferenceElementIds.indexOf(mesh.userData.elementId) >= 0) {
        glowColor = REFERENCE_SELECTION_GLOW_COLOR;
      }
    } else if (state.selectedElementIds.indexOf(mesh.userData.elementId) >= 0) {
      glowColor = SELECTION_GLOW_COLOR;
    }
    mesh.material.emissive.setHex(glowColor);
  }
}

function selectableElementAt(pointerEvent) {
  // The nearest visible, unlocked element under the pointer as { elementId, isReference }, or null.
  const bounds = renderer.domElement.getBoundingClientRect();
  const pointer = new THREE.Vector2(
    ((pointerEvent.clientX - bounds.left) / bounds.width) * 2 - 1,
    -((pointerEvent.clientY - bounds.top) / bounds.height) * 2 + 1
  );
  const raycaster = new THREE.Raycaster();
  raycaster.setFromCamera(pointer, camera);
  let visibleMeshes = elementMeshes().filter(function isShown(mesh) { return mesh.visible; });
  const state = applicationState;
  if (contextGroup.visible && state.sketch && state.sketch.sketch_role !== 'existing_survey') {
    visibleMeshes = visibleMeshes.concat(contextGroup.children.filter(function isShown(mesh) { return mesh.visible; }));
  }
  for (const intersection of raycaster.intersectObjects(visibleMeshes, false)) {
    const mesh = intersection.object;
    if (mesh.userData.contextBuildingId !== undefined) {
      return { contextBuildingId: mesh.userData.contextBuildingId };
    }
    if (isReferenceMesh(mesh)) {
      if (!isElementLayerLocked({ element_type: mesh.userData.elementType }, true)) {
        return { elementId: mesh.userData.elementId, isReference: true };
      }
      continue;
    }
    const element = findElement(mesh.userData.elementId);
    if (element && !isElementLayerLocked(element, false)) {
      return { elementId: element.id, isReference: false };
    }
  }
  return null;
}

function handleClick(pointerEvent) {
  const state = applicationState;
  const hit = selectableElementAt(pointerEvent);
  if (hit && hit.contextBuildingId !== undefined) {
    // City buildings are a selection of their own.
    const buildingIds = state.selectedContextBuildingIds;
    const isBuildingSelected = buildingIds.indexOf(hit.contextBuildingId) >= 0;
    if (pointerEvent.altKey) {
      state.selectedContextBuildingIds = buildingIds.filter(function isOtherBuilding(buildingId) { return buildingId !== hit.contextBuildingId; });
    } else if (pointerEvent.shiftKey) {
      state.selectedContextBuildingIds = isBuildingSelected ? buildingIds : buildingIds.concat([hit.contextBuildingId]);
    } else {
      state.selectedContextBuildingIds = [hit.contextBuildingId];
    }
    state.selectedElementIds = [];
    state.selectedReferenceElementIds = [];
    state.selectedVertexIndex = null;
    notify('selection-changed');
    return;
  }
  if (state.selectedContextBuildingIds.length && !pointerEvent.shiftKey && !pointerEvent.altKey) {
    state.selectedContextBuildingIds = [];
    if (!hit && !state.selectedElementIds.length && !state.selectedReferenceElementIds.length) {
      notify('selection-changed');
      return;
    }
  }
  // Elements of the open sketch and existing elements under it are two separate selections.
  const selectionName = hit && hit.isReference ? 'selectedReferenceElementIds' : 'selectedElementIds';
  const otherSelectionName = hit && hit.isReference ? 'selectedElementIds' : 'selectedReferenceElementIds';
  const isHitSelected = Boolean(hit) && state[selectionName].indexOf(hit.elementId) >= 0;
  if (hit && pointerEvent.altKey) {
    if (!isHitSelected) {
      return;
    }
    state[selectionName] = state[selectionName].filter(function isOtherElement(elementId) { return elementId !== hit.elementId; });
  } else if (hit && pointerEvent.shiftKey) {
    if (isHitSelected) {
      return;
    }
    state[selectionName] = state[selectionName].concat([hit.elementId]);
    state[otherSelectionName] = [];
  } else if (hit) {
    state[selectionName] = [hit.elementId];
    state[otherSelectionName] = [];
  } else if (!pointerEvent.shiftKey && !pointerEvent.altKey && (state.selectedElementIds.length || state.selectedReferenceElementIds.length)) {
    state.selectedElementIds = [];
    state.selectedReferenceElementIds = [];
  } else {
    return;
  }
  state.selectedVertexIndex = null;
  notify('selection-changed');
}

function setDisplayMode(newDisplayMode) {
  // 'diagram': massing blocks in the colour code. 'literal': templates and detailed site models.
  displayMode = newDisplayMode;
  document.getElementById('three-diagram-button').classList.toggle('active', displayMode === 'diagram');
  document.getElementById('three-literal-button').classList.toggle('active', displayMode === 'literal');
  try {
    window.localStorage.setItem(DISPLAY_MODE_STORAGE_KEY, displayMode);
  } catch (storageError) {
    // The choice is only not remembered.
  }
  rebuildSolids();
}

function setShadowsShown(areShadowsShown) {
  document.getElementById('three-show-shadows').checked = areShadowsShown;
  sunLight.castShadow = areShadowsShown;
  if (groundShadowMesh) {
    groundShadowMesh.visible = areShadowsShown && Boolean(applicationState.visibility.aerial);
  }
  try {
    window.localStorage.setItem(SHADOWS_STORAGE_KEY, areShadowsShown ? 'shown' : 'hidden');
  } catch (storageError) {
    // The choice is only not remembered.
  }
  requestShadowUpdate();
}

function resizeRenderer() {
  if (!renderer || !container.clientWidth) {
    return;
  }
  renderer.setSize(container.clientWidth, container.clientHeight);
  camera.aspect = container.clientWidth / container.clientHeight;
  camera.updateProjectionMatrix();
}

function animate() {
  if (!isAnimating) {
    return;
  }
  controls.update();
  // Models arrive one by one; drawing the shadow map again every few seconds costs little and never leaves it stale.
  const timeMilliseconds = window.performance.now();
  if (timeMilliseconds - lastShadowRefreshTimeMilliseconds > SHADOW_REFRESH_INTERVAL_MILLISECONDS) {
    lastShadowRefreshTimeMilliseconds = timeMilliseconds;
    requestShadowUpdate();
  }
  renderer.render(scene, camera);
  window.requestAnimationFrame(animate);
}

function initializeScene() {
  container = document.getElementById('three-container');
  // The logarithmic depth buffer keeps surfaces a few centimetres apart from flickering, also far from the camera.
  renderer = new THREE.WebGLRenderer({ antialias: true, preserveDrawingBuffer: true, logarithmicDepthBuffer: true });
  renderer.setPixelRatio(window.devicePixelRatio || 1);
  container.appendChild(renderer.domElement);
  scene = new THREE.Scene();
  scene.background = new THREE.Color(0xcfd8e3);
  camera = new THREE.PerspectiveCamera(40, 1, 5, 12000);
  camera.up.set(0, 0, 1);
  // A district is wider than a station: the start view and the shadowed area grow with the site.
  const site = applicationState.siteConfig || {};
  const siteSizeFactor = Math.max(1, (site.fit_view_width_meters || 0) / DEFAULT_SITE_WIDTH_METERS);
  const shadowAreaHalfSideMeters = SHADOW_AREA_HALF_SIDE_METERS * siteSizeFactor;
  const sunDistanceMeters = SUN_DISTANCE_METERS * siteSizeFactor;
  camera.position.set(-520 * siteSizeFactor, -980 * siteSizeFactor, 720 * siteSizeFactor);
  controls = new OrbitControls(camera, renderer.domElement);
  controls.target.set(0, 0, 0);
  controls.enableDamping = true;
  controls.maxPolarAngle = Math.PI / 2 - 0.02;

  // The sky lights the model from all sides and is what glass and metal reflect.
  scene.environment = createSkyTexture();
  scene.environmentRotation.set(Math.PI / 2, 0, 0);
  scene.environmentIntensity = SKY_LIGHT_INTENSITY;
  sunLight = new THREE.DirectionalLight(0xffffff, SUN_LIGHT_INTENSITY);
  sunLight.position.copy(SUN_DIRECTION).multiplyScalar(sunDistanceMeters);
  sunLight.shadow.mapSize.set(SHADOW_MAP_SIZE_PIXELS, SHADOW_MAP_SIZE_PIXELS);
  sunLight.shadow.camera.left = -shadowAreaHalfSideMeters;
  sunLight.shadow.camera.right = shadowAreaHalfSideMeters;
  sunLight.shadow.camera.bottom = -shadowAreaHalfSideMeters;
  sunLight.shadow.camera.top = shadowAreaHalfSideMeters;
  sunLight.shadow.camera.near = sunDistanceMeters - 2 * shadowAreaHalfSideMeters;
  sunLight.shadow.camera.far = sunDistanceMeters + 2 * shadowAreaHalfSideMeters;
  sunLight.shadow.bias = -0.0002;
  sunLight.shadow.normalBias = 0.35;
  scene.add(sunLight);
  // The shadow map is kept from frame to frame and drawn again only after a change of the model.
  renderer.shadowMap.enabled = true;
  renderer.shadowMap.type = THREE.PCFSoftShadowMap;
  renderer.shadowMap.autoUpdate = false;

  modelGroup = new THREE.Group();
  contextGroup = new THREE.Group();
  existingGroup = new THREE.Group();
  proposalGroup = new THREE.Group();
  modelGroup.add(contextGroup);
  contextRoadGroup = new THREE.Group();
  modelGroup.add(contextRoadGroup);
  modelGroup.add(existingGroup);
  modelGroup.add(proposalGroup);
  scene.add(modelGroup);

  document.getElementById('three-show-roof').addEventListener('change', applyVisibilityOptions);
  document.getElementById('three-show-shadows').addEventListener('change', function switchShadows(changeEvent) {
    setShadowsShown(changeEvent.target.checked);
  });
  let areShadowsShownAtStart = true;
  try {
    areShadowsShownAtStart = window.localStorage.getItem(SHADOWS_STORAGE_KEY) !== 'hidden';
  } catch (storageError) {
    areShadowsShownAtStart = true;
  }
  setShadowsShown(areShadowsShownAtStart);
  try {
    displayMode = window.localStorage.getItem(DISPLAY_MODE_STORAGE_KEY) === 'diagram' ? 'diagram' : 'literal';
  } catch (storageError) {
    displayMode = 'literal';
  }
  document.getElementById('three-diagram-button').addEventListener('click', function showDiagram() { setDisplayMode('diagram'); });
  document.getElementById('three-literal-button').addEventListener('click', function showLiteral() { setDisplayMode('literal'); });
  setDisplayMode(displayMode);
  // A click that did not turn into a camera drag selects.
  renderer.domElement.addEventListener('pointerdown', function rememberPointerDown(pointerEvent) {
    pointerDownPosition = pointerEvent.button === 0 ? [pointerEvent.clientX, pointerEvent.clientY] : null;
  });
  renderer.domElement.addEventListener('pointerup', function selectOnClick(pointerEvent) {
    if (!pointerDownPosition) {
      return;
    }
    const movedPixels = Math.hypot(pointerEvent.clientX - pointerDownPosition[0], pointerEvent.clientY - pointerDownPosition[1]);
    pointerDownPosition = null;
    if (movedPixels <= CLICK_MOVE_LIMIT_PIXELS) {
      handleClick(pointerEvent);
    }
  });
  window.addEventListener('resize', resizeRenderer);
}

export function showThreeView() {
  if (!renderer) {
    initializeScene();
  }
  buildContext();
  rebuildSolids();
  resizeRenderer();
  if (!isAnimating) {
    isAnimating = true;
    animate();
  }
}

export function hideThreeView() {
  isAnimating = false;
}

subscribe('layers-changed', applyVisibilityOptions);
subscribe('selection-changed', applySelectionHighlight);
