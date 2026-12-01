// Start-up, server communication (load / save / evaluate / build) and the top bar.

import { applicationState, subscribe, notify, undo, redo, projectApiUrl, projectFileUrl, restoreClipboard, collectLayerSettings, applyLayerSettings } from './state.js';
import { initializeCanvasView, requestRender, fitView, setTrackAligned, setActiveLevel } from './canvas_view.js';
import { initializePanels } from './panels.js';
import { showThreeView, hideThreeView, rebuildSolids } from './view3d.js';
import { showComparisonView } from './comparison_view.js';

const EXISTING_SKETCH_NAME = 'existing';
const DEFAULT_NEW_SKETCH_NAME = 'proposal_01';
const LAST_SKETCH_STORAGE_KEY_PREFIX = 'station_app_last_sketch_';
const LAST_PROJECT_STORAGE_KEY = 'station_app_last_project';
const PROJECT_KEY_PATTERN = /^[A-Za-z0-9_-]{1,60}$/;
const EVALUATION_DELAY_MILLISECONDS = 450;
const MESSAGE_DURATION_MILLISECONDS = 7000;
const SKETCH_NAME_PATTERN = /^[A-Za-z0-9_-]{1,60}$/;

let evaluationTimer = null;
let evaluationSequenceNumber = 0;
let messageTimer = null;

function showMessage(text, staysVisible) {
  const messageBox = document.getElementById('message-box');
  messageBox.textContent = text;
  messageBox.hidden = false;
  window.clearTimeout(messageTimer);
  if (!staysVisible) {
    messageTimer = window.setTimeout(function hideMessage() { messageBox.hidden = true; }, MESSAGE_DURATION_MILLISECONDS);
  }
}

async function requestJson(url, method, body) {
  const response = await fetch(url, {
    method: method || 'GET',
    headers: body ? { 'Content-Type': 'application/json' } : undefined,
    body: body ? JSON.stringify(body) : undefined,
  });
  const payload = await response.json();
  if (!response.ok) {
    throw new Error(payload.error || ('request failed: ' + response.status));
  }
  return payload;
}

function loadImage(url) {
  return new Promise(function executor(resolve, reject) {
    const image = new Image();
    image.onload = function onLoad() { resolve(image); };
    image.onerror = function onError() { reject(new Error('could not load ' + url)); };
    image.src = url;
  });
}

function rememberValue(storageKey, value) {
  try {
    window.localStorage.setItem(storageKey, value);
  } catch (storageError) {
    // Storage can be unavailable; the app works without it.
  }
}

function readRememberedValue(storageKey) {
  try {
    return window.localStorage.getItem(storageKey);
  } catch (storageError) {
    return null;
  }
}

function rememberLastSketch(sketchName) {
  rememberValue(LAST_SKETCH_STORAGE_KEY_PREFIX + applicationState.project.project_key, sketchName);
}

function readLastSketch() {
  return readRememberedValue(LAST_SKETCH_STORAGE_KEY_PREFIX + applicationState.project.project_key);
}

async function requestJsonOrNull(url) {
  // For project files that a new project may not have yet.
  try {
    return await requestJson(url);
  } catch (requestError) {
    return null;
  }
}

let lastSavedClockTime = null;

function updateSaveStatus() {
  const state = applicationState;
  const sketchName = state.sketch ? state.sketch.sketch_name : '';
  let statusText = sketchName + ': unsaved changes';
  if (!state.hasUnsavedChanges) {
    statusText = sketchName + (lastSavedClockTime ? ': saved ' + lastSavedClockTime : ': no changes');
  }
  document.getElementById('save-status').textContent = statusText;
}

function clockTimeNow() {
  return new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' });
}

async function refreshSketchList() {
  const state = applicationState;
  state.sketchList = (await requestJson(projectApiUrl('sketches'))).sketches;
  const select = document.getElementById('sketch-select');
  select.replaceChildren();
  const listedNames = state.sketchList.map(function getName(entry) { return entry.sketch_name; });
  if (state.sketch && listedNames.indexOf(state.sketch.sketch_name) < 0) {
    listedNames.push(state.sketch.sketch_name);
  }
  for (const sketchName of listedNames) {
    const option = document.createElement('option');
    option.value = sketchName;
    option.textContent = sketchName === EXISTING_SKETCH_NAME ? 'existing (survey)' : sketchName;
    option.selected = Boolean(state.sketch) && state.sketch.sketch_name === sketchName;
    select.appendChild(option);
  }
}

function activateSketch(sketch) {
  const state = applicationState;
  state.sketch = sketch;
  state.undoStack = [];
  state.redoStack = [];
  state.selectedElementId = null;
  state.selectedReferenceElementIds = [];
  state.selectedContextBuildingIds = [];
  state.selectedVertexIndex = null;
  state.draftPoints = [];
  state.hasUnsavedChanges = false;
  state.evaluation = null;
  lastSavedClockTime = null;
  rememberLastSketch(sketch.sketch_name);
  if (!sketch.levels.some(function isActive(level) { return level.key === state.activeLevelKey; })) {
    state.activeLevelKey = 'G';
  }
  applyLayerSettings(sketch.layer_settings);
  notify('sketch-loaded');
  notify('layers-changed');
  setActiveLevel(state.activeLevelKey);
  updateSaveStatus();
  scheduleEvaluation(0);
}

function createEmptyProposal(sketchName) {
  const reference = applicationState.existingSketchSource;
  return {
    protocol_version: applicationState.protocol.protocol_version,
    sketch_name: sketchName,
    sketch_role: 'proposal',
    description: '',
    site_key: applicationState.project.site_key,
    coordinate_frame: reference.coordinate_frame,
    levels: JSON.parse(JSON.stringify(reference.levels)),
    elements: [],
  };
}

async function openSketch(sketchName) {
  const state = applicationState;
  const isListed = state.sketchList.some(function matchesName(entry) { return entry.sketch_name === sketchName; });
  let sketch = null;
  if (isListed) {
    sketch = await requestJson(projectApiUrl('sketches/' + sketchName));
  } else {
    sketch = createEmptyProposal(sketchName);
  }
  if (!sketch.levels || !sketch.levels.length) {
    sketch.levels = JSON.parse(JSON.stringify(state.existingSketchSource.levels));
  }
  state.existingSketch = sketch.sketch_role === 'existing_survey' ? null : state.existingSketchSource;
  activateSketch(sketch);
  await refreshSketchList();
}

async function saveSketch() {
  const state = applicationState;
  if (!state.sketch) {
    return;
  }
  try {
    state.sketch.layer_settings = collectLayerSettings();
    await requestJson(projectApiUrl('sketches/' + state.sketch.sketch_name), 'PUT', state.sketch);
    state.hasUnsavedChanges = false;
    lastSavedClockTime = clockTimeNow();
    if (state.sketch.sketch_role === 'existing_survey') {
      state.existingSketchSource = JSON.parse(JSON.stringify(state.sketch));
    }
    updateSaveStatus();
    await refreshSketchList();
  } catch (saveError) {
    showMessage('Save failed: ' + saveError.message);
  }
}

async function saveSketchAs(newSketchName) {
  // Writes the open sketch as a new scheme and continues on the new one. The original file stays as last saved.
  const state = applicationState;
  if (!state.sketch) {
    return false;
  }
  if (state.sketch.sketch_role === 'existing_survey') {
    showMessage('The survey of the existing station cannot be saved as a scheme. Use "New empty" for a proposal; it shows the survey underneath.');
    return false;
  }
  if (state.sketchList.some(function matchesName(entry) { return entry.sketch_name === newSketchName; })) {
    showMessage('A sketch named "' + newSketchName + '" already exists. Type another name.');
    return false;
  }
  try {
    const copiedSketch = JSON.parse(JSON.stringify(state.sketch));
    copiedSketch.sketch_name = newSketchName;
    copiedSketch.layer_settings = collectLayerSettings();
    await requestJson(projectApiUrl('sketches/' + newSketchName), 'PUT', copiedSketch);
    state.sketch = copiedSketch;
    state.hasUnsavedChanges = false;
    lastSavedClockTime = clockTimeNow();
    rememberLastSketch(newSketchName);
    updateSaveStatus();
    await refreshSketchList();
    showMessage('Saved as new scheme "' + newSketchName + '". You are now working on it.');
    return true;
  } catch (saveError) {
    showMessage('Save as failed: ' + saveError.message);
    return false;
  }
}

async function evaluateSketch() {
  const state = applicationState;
  if (!state.sketch) {
    return;
  }
  evaluationSequenceNumber += 1;
  const requestSequenceNumber = evaluationSequenceNumber;
  const statusElement = document.getElementById('specs-status');
  statusElement.textContent = '· updating';
  try {
    const evaluation = await requestJson(projectApiUrl('evaluate'), 'POST', { sketch: state.sketch });
    if (requestSequenceNumber !== evaluationSequenceNumber) {
      return;
    }
    state.evaluation = evaluation;
    statusElement.textContent = '';
    notify('evaluation-changed');
    if (state.viewMode === 'three') {
      rebuildSolids();
    }
  } catch (evaluationError) {
    statusElement.textContent = '· ' + evaluationError.message;
  }
}

function scheduleEvaluation(delayMilliseconds) {
  window.clearTimeout(evaluationTimer);
  evaluationTimer = window.setTimeout(
    evaluateSketch, delayMilliseconds === undefined ? EVALUATION_DELAY_MILLISECONDS : delayMilliseconds
  );
}

async function buildModel() {
  const state = applicationState;
  await saveSketch();
  showMessage('Building USD, specification sheet and plan drawings …', true);
  try {
    const outputs = await requestJson(projectApiUrl('build'), 'POST', { sketch_name: state.sketch.sketch_name });
    const lines = ['Built:', outputs.root_stage_file];
    if (outputs.proposal_file) {
      lines.push(outputs.proposal_file);
    }
    lines.push(outputs.specification_file);
    for (const message of outputs.messages || []) {
      lines.push(message);
    }
    showMessage(lines.join('\n'));
  } catch (buildError) {
    showMessage('Build failed: ' + buildError.message);
  }
}

function setViewMode(viewMode) {
  const state = applicationState;
  state.viewMode = viewMode;
  const isPlan = viewMode === 'plan';
  const isThree = viewMode === 'three';
  const isComparison = viewMode === 'comparison';
  document.getElementById('plan-canvas').hidden = !isPlan;
  document.getElementById('level-switcher').hidden = !isPlan;
  document.getElementById('status-bar').hidden = !isPlan;
  document.getElementById('three-container').hidden = !isThree;
  document.getElementById('three-controls').hidden = !isThree;
  document.getElementById('comparison-view').hidden = !isComparison;
  document.getElementById('view-2d-button').classList.toggle('active', isPlan);
  document.getElementById('view-3d-button').classList.toggle('active', isThree);
  document.getElementById('view-comparison-button').classList.toggle('active', isComparison);
  if (!isThree) {
    hideThreeView();
  }
  if (isPlan) {
    requestRender();
  } else if (isThree) {
    showThreeView();
  } else {
    showComparisonView();
  }
}

function buildProjectSelect() {
  const state = applicationState;
  const select = document.getElementById('project-select');
  select.replaceChildren();
  for (const project of state.projectList) {
    const option = document.createElement('option');
    option.value = project.project_key;
    option.textContent = project.display_name;
    option.selected = project.project_key === state.project.project_key;
    select.appendChild(option);
  }
  select.addEventListener('change', async function switchProject() {
    const requestedProjectKey = select.value;
    if (applicationState.hasUnsavedChanges) {
      await saveSketch();
    }
    rememberValue(LAST_PROJECT_STORAGE_KEY, requestedProjectKey);
    window.location.search = '?project=' + encodeURIComponent(requestedProjectKey);
  });
}

function connectPanelToggle(buttonId, panelId, storageKey, shortcutKey) {
  const button = document.getElementById(buttonId);
  const panel = document.getElementById(panelId);
  function setPanelShown(isShown) {
    panel.hidden = !isShown;
    button.classList.toggle('active', isShown);
    rememberValue(storageKey, isShown ? 'shown' : 'hidden');
    // The drawing area changes size: let the plan and the 3D view adapt.
    window.dispatchEvent(new Event('resize'));
  }
  button.addEventListener('click', function togglePanel() { setPanelShown(panel.hidden); });
  window.addEventListener('keydown', function togglePanelByKey(keyboardEvent) {
    if (isPlainKeyOutsideFields(keyboardEvent) && keyboardEvent.key === shortcutKey) {
      setPanelShown(panel.hidden);
    }
  });
  if (readRememberedValue(storageKey) === 'hidden') {
    setPanelShown(false);
  }
  return { isShown: function isPanelShown() { return !panel.hidden; }, setShown: setPanelShown };
}

function isPlainKeyOutsideFields(keyboardEvent) {
  const targetTagName = keyboardEvent.target && keyboardEvent.target.tagName;
  const isTyping = targetTagName === 'INPUT' || targetTagName === 'TEXTAREA' || targetTagName === 'SELECT';
  return !isTyping && !keyboardEvent.ctrlKey && !keyboardEvent.metaKey && !keyboardEvent.altKey;
}

function connectAllPanelsToggle(panelToggles) {
  // The ~ key hides every side panel that is shown; pressed again, it brings the same panels back.
  let panelTogglesToRestore = panelToggles;
  window.addEventListener('keydown', function toggleAllPanelsByKey(keyboardEvent) {
    if (!isPlainKeyOutsideFields(keyboardEvent) || keyboardEvent.code !== 'Backquote') {
      return;
    }
    keyboardEvent.preventDefault();
    const shownPanelToggles = panelToggles.filter(function isShown(panelToggle) { return panelToggle.isShown(); });
    if (shownPanelToggles.length) {
      panelTogglesToRestore = shownPanelToggles;
      for (const panelToggle of shownPanelToggles) {
        panelToggle.setShown(false);
      }
    } else {
      for (const panelToggle of panelTogglesToRestore) {
        panelToggle.setShown(true);
      }
    }
  });
}

function connectTopBar() {
  connectAllPanelsToggle([
    connectPanelToggle('toggle-left-panel-button', 'left-panel', 'station_app_left_panel', '['),
    connectPanelToggle('toggle-right-panel-button', 'right-panel', 'station_app_right_panel', ']'),
  ]);
  document.getElementById('save-button').addEventListener('click', saveSketch);
  document.getElementById('build-button').addEventListener('click', buildModel);
  document.getElementById('undo-button').addEventListener('click', function undoClick() { undo(); requestRender(); });
  document.getElementById('redo-button').addEventListener('click', function redoClick() { redo(); requestRender(); });
  document.getElementById('fit-button').addEventListener('click', fitView);
  document.getElementById('view-2d-button').addEventListener('click', function showPlan() { setViewMode('plan'); });
  document.getElementById('view-3d-button').addEventListener('click', function showThree() { setViewMode('three'); });
  document.getElementById('view-comparison-button').addEventListener('click', function showComparison() { setViewMode('comparison'); });
  const orientationButton = document.getElementById('orientation-button');
  orientationButton.addEventListener('click', function toggleOrientation() {
    setTrackAligned(!applicationState.isTrackAligned);
    orientationButton.classList.toggle('active', applicationState.isTrackAligned);
  });
  document.getElementById('sketch-select').addEventListener('change', async function switchSketch(changeEvent) {
    const requestedSketchName = changeEvent.target.value;
    if (applicationState.hasUnsavedChanges) {
      await saveSketch();
    }
    await openSketch(requestedSketchName);
  });
  document.getElementById('save-as-button').addEventListener('click', async function saveAsNewSketch() {
    const nameInput = document.getElementById('new-sketch-name');
    const sketchName = nameInput.value.trim();
    if (!SKETCH_NAME_PATTERN.test(sketchName)) {
      showMessage('Type a name for the new scheme in the box first (letters, digits, _ and - only), then press Save as.');
      nameInput.focus();
      return;
    }
    if (await saveSketchAs(sketchName)) {
      nameInput.value = '';
    }
  });
  document.getElementById('new-sketch-button').addEventListener('click', async function startNewSketch() {
    const nameInput = document.getElementById('new-sketch-name');
    const sketchName = nameInput.value.trim();
    if (!SKETCH_NAME_PATTERN.test(sketchName)) {
      showMessage('Type a name for the new sketch first (letters, digits, _ and - only).');
      nameInput.focus();
      return;
    }
    if (applicationState.sketchList.some(function matchesName(entry) { return entry.sketch_name === sketchName; })) {
      showMessage('A sketch named "' + sketchName + '" already exists — it is opened instead.');
    }
    if (applicationState.hasUnsavedChanges) {
      await saveSketch();
    }
    await openSketch(sketchName);
    nameInput.value = '';
  });
  window.addEventListener('beforeunload', function warnAboutUnsavedChanges(unloadEvent) {
    if (applicationState.hasUnsavedChanges) {
      unloadEvent.preventDefault();
      unloadEvent.returnValue = '';
    }
  });
}

async function start() {
  const state = applicationState;
  try {
    const registry = await requestJson('/api/projects');
    state.projectList = registry.projects;
    const requestedProjectKey = new URLSearchParams(window.location.search).get('project');
    const candidateProjectKeys = [
      requestedProjectKey && PROJECT_KEY_PATTERN.test(requestedProjectKey) ? requestedProjectKey : null,
      readRememberedValue(LAST_PROJECT_STORAGE_KEY),
      registry.default_project_key,
    ];
    for (const candidateProjectKey of candidateProjectKeys) {
      const matchingProject = state.projectList.find(function matchesKey(project) { return project.project_key === candidateProjectKey; });
      if (matchingProject) {
        state.project = matchingProject;
        break;
      }
    }
    if (!state.project) {
      state.project = state.projectList[0];
    }
    if (!state.project) {
      throw new Error('projects.json lists no project');
    }
    rememberValue(LAST_PROJECT_STORAGE_KEY, state.project.project_key);
    document.title = state.project.display_name + ' — Station App';

    const siteKey = state.project.site_key;
    const loaded = await Promise.all([
      requestJson(projectFileUrl('04_sketchboard/sketch_protocol.json')),
      requestJson(projectFileUrl('site_config.json')),
      requestJsonOrNull(projectFileUrl('data/sites/' + siteKey + '.json')),
      requestJsonOrNull(projectFileUrl('data/aerial/' + siteKey + '.json')),
      requestJson(projectApiUrl('sketches')),
      requestJsonOrNull(projectFileUrl('data/landmarks/landmarks.json')),
      requestJsonOrNull(projectFileUrl('data/roads/roads.json')),
    ]);
    state.protocol = loaded[0];
    state.allSites = loaded[1].sites;
    state.siteConfig = loaded[1].sites[siteKey];
    state.siteLayers = loaded[2];
    state.aerialExtent = loaded[3] ? loaded[3].extent_local_meters : null;
    state.sketchList = loaded[4].sketches;
    state.landmarks = loaded[5] ? loaded[5].landmarks : [];
    state.roadModel = loaded[6];
    // A project with a road model shows its roads from the start.
    state.visibility.contextRoads = Boolean(state.roadModel);
    const templateListing = await requestJsonOrNull('/api/templates');
    state.buildingTemplates = templateListing ? templateListing.templates : [];
    const hasSurveySketch = state.sketchList.some(function isSurvey(entry) { return entry.sketch_name === EXISTING_SKETCH_NAME; });
    if (hasSurveySketch) {
      state.existingSketchSource = await requestJson(projectApiUrl('sketches/' + EXISTING_SKETCH_NAME));
    } else {
      // A project without a survey yet: proposals start from the protocol's default levels.
      state.existingSketchSource = {
        sketch_name: EXISTING_SKETCH_NAME,
        sketch_role: 'existing_survey',
        coordinate_frame: 'metres east / north of the site centre',
        levels: JSON.parse(JSON.stringify(state.protocol.default_levels)),
        elements: [],
      };
    }
    for (const elementType of state.protocol.element_types) {
      state.elementTypesByKey[elementType.key] = elementType;
    }
    for (const program of state.protocol.programs) {
      state.programsByKey[program.key] = program;
    }
  } catch (startError) {
    showMessage('Could not load project data: ' + startError.message + '\nStart the app with app.bat (python app/serve.py)', true);
    return;
  }

  restoreClipboard();
  initializeCanvasView();
  initializePanels();
  connectTopBar();
  buildProjectSelect();
  subscribe('sketch-changed', function onSketchChanged() {
    updateSaveStatus();
    scheduleEvaluation();
  });
  subscribe('save-requested', saveSketch);

  const proposalNames = state.sketchList
    .filter(function isProposal(entry) { return entry.sketch_role !== 'existing_survey'; })
    .map(function getName(entry) { return entry.sketch_name; });
  const lastSketchName = readLastSketch();
  const requestedName = new URLSearchParams(window.location.search).get('sketch');
  let initialSketchName = DEFAULT_NEW_SKETCH_NAME;
  if (requestedName && SKETCH_NAME_PATTERN.test(requestedName)) {
    initialSketchName = requestedName;
  } else if (lastSketchName && state.sketchList.some(function matchesName(entry) { return entry.sketch_name === lastSketchName; })) {
    initialSketchName = lastSketchName;
  } else if (proposalNames.length) {
    initialSketchName = proposalNames[0];
  }
  await openSketch(initialSketchName);

  if (!state.aerialExtent) {
    return;
  }
  loadImage(projectFileUrl('data/aerial/' + state.project.site_key + '.jpg')).then(function onAerialLoaded(image) {
    state.aerialImage = image;
    requestRender();
  }).catch(function onAerialFailed(loadError) {
    showMessage(loadError.message);
  });
}

start();
