document.addEventListener('DOMContentLoaded', () => {
  const form = document.getElementById('diagnose-form');
  const status = document.getElementById('status');
  const summary = document.getElementById('summary');
  const feedback = document.getElementById('feedback');
  const feedbackHeading = document.getElementById('feedback-heading');
  const feedbackSources = document.getElementById('feedback-sources');
  const feedbackSourcesList = document.getElementById('feedback-sources-list');
  const evidence = document.getElementById('evidence');
  const repairSteps = document.getElementById('repair-steps');
  const problemInfo = document.getElementById('problem-info');
  const problemList = document.getElementById('problem-list');
  const diagnosisMeta = document.getElementById('diagnosis-meta');
  const feedbackPanel = document.getElementById('feedback-panel');
  const evidencePanel = document.getElementById('evidence-panel');
  const repairPanel = document.getElementById('repair-panel');
  const semanticPanel = document.getElementById('semantic-panel');
  const semanticNotes = document.getElementById('semantic-notes');
  const problemSelector = document.getElementById('problem_selector');
  const topicProgress = document.getElementById('topic-progress');
  const topicProgressTitle = document.getElementById('topic-progress-title');
  const topicProgressValues = document.getElementById('topic-progress-values');
  const profileDialog = document.getElementById('skill-profile');
  const profileStatus = document.getElementById('skill-profile-status');
  const profileList = document.getElementById('skill-profile-list');
  const openSkillProfile = document.getElementById('open-skill-profile');
  let profileRequest;
  const percent = new Intl.NumberFormat('vi-VN', {style: 'percent'});
  let learnerId;
  let exerciseVersion = 0;
  let progressRevision = 0;
  const problemStatement = document.getElementById('problem_statement');
  const sourceCode = document.getElementById('source_code');
  const sourceEditor = document.getElementById('source-editor');
  const sourceLineNumbers = document.getElementById('source-line-numbers');
  let displayedLineCount = 0;

  function matchSourceScroll() {
    sourceLineNumbers.style.transform = 'translateY(-' + sourceCode.scrollTop + 'px)';
  }

  function updateSourceLineNumbers() {
    const count = sourceCode.value.split('\n').length;
    if (count !== displayedLineCount) {
      sourceLineNumbers.textContent = Array.from({length: count}, (_, index) => index + 1).join('\n');
      sourceEditor.style.setProperty('--line-number-chars', Math.max(2, String(count).length));
      displayedLineCount = count;
    }
    matchSourceScroll();
  }

  sourceCode.addEventListener('input', updateSourceLineNumbers);
  sourceCode.addEventListener('scroll', matchSourceScroll);
  updateSourceLineNumbers();
  const testInput = document.getElementById('test_input');
  const expectedOutput = document.getElementById('expected_output');
  const clearBtn = document.getElementById('clear-output');
  const diagnosisMode = document.getElementById('diagnosis-mode');
  const diagnosisTestCases = document.getElementById('diagnosis-test-cases');
  const llmProviderField = document.getElementById('llm-provider-field');
  const llmBackend = document.getElementById('llm-backend');
  const llmModelField = document.getElementById('llm-model-field');
  const llmModel = document.getElementById('llm-model');
  const llmModelStatus = document.getElementById('llm-model-status');
  const llmGeminiNote = document.getElementById('llm-gemini-note');
  const llmDeepseekNote = document.getElementById('llm-deepseek-note');
  const llmNames = { local: 'Ollama Local', gemini: 'Google Gemini', deepseek: 'DeepSeek' };
  let llmModelVersion = 0;

  function readPreference(key) {
    try {
      return localStorage.getItem(key);
    } catch {
      return null;
    }
  }

  function savePreference(key, value) {
    try {
      localStorage.setItem(key, value);
    } catch {
      // Preferences still work for the current page when storage is unavailable.
    }
  }

  function newId() {
    return crypto.randomUUID?.() ?? Array.from(crypto.getRandomValues(new Uint8Array(16)),
      byte => byte.toString(16).padStart(2, '0')).join('');
  }

  function getLearnerId() {
    if (!learnerId) {
      learnerId = readPreference('ke-uni-learner') || newId();
      savePreference('ke-uni-learner', learnerId);
    }
    return learnerId;
  }

  function showTopicProgress(category, message) {
    topicProgressTitle.textContent = category ? 'Tiến độ chủ đề · ' + category : 'Tiến độ chủ đề';
    topicProgressValues.textContent = message;
    topicProgress.hidden = false;
  }

  function renderTopicProgress(profile) {
    const level = profile.attempts ? percent.format(profile.score) : 'Chưa có đánh giá';
    showTopicProgress(profile.category, 'Mức độ thành thạo · ' + level
      + ' | Lượt nộp đã chấm · ' + profile.attempts);
  }

  const modelPreferenceKey = backend => 'ke-uni-model-' + backend;
  const selectedBackend = () => diagnosisMode.value === 'rule_only' ? '' : llmBackend.value;

  async function loadModels() {
    const backend = selectedBackend();
    const version = ++llmModelVersion;
    diagnosisTestCases.hidden = diagnosisMode.value === 'llm_only';
    llmProviderField.hidden = !backend;
    llmBackend.disabled = !backend;
    llmModelField.hidden = !backend;
    llmGeminiNote.hidden = backend !== 'gemini';
    llmDeepseekNote.hidden = backend !== 'deepseek';
    llmModel.replaceChildren();
    llmModel.disabled = true;
    llmModelStatus.textContent = '';
    if (!backend) return;

    const saved = readPreference(modelPreferenceKey(backend));
    llmModelStatus.textContent = 'Đang tải model…';
    try {
      const response = await fetch('/llm/models/' + backend);
      const data = await response.json();
      if (version !== llmModelVersion) return;
      if (!response.ok) {
        const message = backend === 'gemini' && response.status === 503
          ? 'Google Gemini chưa được cấu hình trên máy chủ.'
          : data.detail || 'Không tải được danh sách model.';
        throw new Error(message);
      }
      if (!data.models.length) {
        llmModelStatus.textContent = 'Chưa có model khả dụng.';
        return;
      }
      const placeholder = document.createElement('option');
      placeholder.value = '';
      placeholder.textContent = 'Chọn model';
      llmModel.append(placeholder);
      for (const name of data.models) {
        const option = document.createElement('option');
        option.value = name;
        option.textContent = name;
        llmModel.append(option);
      }
      llmModel.value = data.models.includes(saved) ? saved : '';
      if ((backend === 'gemini' || backend === 'deepseek') && data.models.length === 1) llmModel.value = data.models[0];
      updateAssistantVisibility();
      llmModelStatus.textContent = '';
      llmModel.disabled = false;
    } catch (error) {
      if (version !== llmModelVersion) return;
      llmModelStatus.textContent = error.message;
      if (saved && backend === 'local') {
        const option = document.createElement('option');
        option.value = saved;
        option.textContent = saved;
        llmModel.append(option);
        llmModel.value = saved;
        updateAssistantVisibility();
        llmModel.disabled = false;
      }
    }
  }

  const savedBackend = readPreference('ke-uni-llm-backend');
  const savedMode = readPreference('ke-uni-diagnosis-mode');
  if (Object.hasOwn(llmNames, savedBackend)) llmBackend.value = savedBackend;
  if (savedMode === 'rule') {
    diagnosisMode.value = 'rule_only';
  } else if (['rule_only', 'hybrid', 'llm_only'].includes(savedMode)) {
    diagnosisMode.value = savedMode;
  } else if (Object.hasOwn(llmNames, savedBackend)) {
    diagnosisMode.value = 'hybrid';
  }
  diagnosisMode.addEventListener('change', () => {
    savePreference('ke-uni-diagnosis-mode', diagnosisMode.value);
    updateAssistantVisibility();
    loadModels();
  });
  llmBackend.addEventListener('change', () => {
    savePreference('ke-uni-llm-backend', llmBackend.value);
    updateAssistantVisibility();
    loadModels();
  });
  llmModel.addEventListener('change', () => {
    savePreference(modelPreferenceKey(llmBackend.value), llmModel.value);
    updateAssistantVisibility();
  });
  loadModels();
  const hintHome = document.getElementById('hint-home');
  const hintSection = document.getElementById('adaptive-hint');
  const hintText = document.getElementById('hint-text');
  const hintHistoryStatus = document.getElementById('hint-history-status');
  const historyBox = document.getElementById('learning-history');
  const historyList = document.getElementById('learning-history-list');
  const historyStatus = document.getElementById('learning-history-status');
  const moreHelp = document.getElementById('more-help');
  const learningPath = document.getElementById('learning-path');
  const learningPathTitle = document.getElementById('learning-path-title');
  const learningPathDescription = document.getElementById('learning-path-description');
  const conceptSection = document.getElementById('concept-map');
  const learningGraph = document.getElementById('learning-graph');
  const learningGraphLinks = document.getElementById('learning-graph-links');
  const graphDiagram = document.getElementById('kg-diagram');
  const diagramViewButton = document.getElementById('kg-diagram-view');
  const listViewButton = document.getElementById('kg-list-view');
  const graphView = new LearningGraphView(
    document.getElementById('kg-stage'),
    document.getElementById('kg-edges'),
    document.getElementById('kg-node-detail'),
  );
  const setGraphView = diagram => {
    graphDiagram.hidden = !diagram;
    learningGraphLinks.hidden = diagram;
    diagramViewButton.setAttribute('aria-pressed', String(diagram));
    listViewButton.setAttribute('aria-pressed', String(!diagram));
  };
  diagramViewButton.addEventListener('click', () => setGraphView(true));
  listViewButton.addEventListener('click', () => setGraphView(false));
  const conceptRelationships = document.getElementById('concept-relationships');
  const conceptMore = document.getElementById('concept-more');
  const conceptExtraRelationships = document.getElementById('concept-extra-relationships');
  const assistantSection = document.getElementById('assistant-chat');
  const assistantLog = document.getElementById('assistant-log');
  const assistantForm = document.getElementById('assistant-form');
  const assistantQuestion = document.getElementById('assistant-question');
  const assistantSubmit = document.getElementById('assistant-submit');
  const assistantStatus = document.getElementById('assistant-status');
  let assistantProvider = null;
  const diagnosisDetails = document.getElementById('diagnosis-details');
  const hintTracks = new Map();
  let trackedHintViews = null;
  let historyVersion = 0;
  let activeIssue = null;
  let activeHintButton = null;
  let conversationId = null;
  let resultVersion = 0;

  async function recordHintView(issueIndex, hint) {
    const tracked = trackedHintViews;
    if (!conversationId || !tracked) return;
    const key = JSON.stringify([issueIndex, hint.level]);
    if (tracked.has(key)) return;
    tracked.add(key);
    hintHistoryStatus.textContent = '';
    try {
      const response = await fetch('/hint-view', {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({conversation_id: conversationId, issue_index: issueIndex, hint_level: hint.level}),
        keepalive: true,
      });
      if (!response.ok) throw new Error(response.status);
      if (trackedHintViews === tracked && historyBox.open) loadHistory();
    } catch {
      tracked.delete(key);
      if (trackedHintViews === tracked) {
        hintHistoryStatus.textContent = 'Chưa lưu được lượt xem. Mở lại gợi ý để thử lại.';
      }
    }
  }

  function renderHint() {
    const track = hintTracks.get(activeIssue);
    const hint = track?.hints[track.index];
    hintSection.hidden = !hint;
    hintText.textContent = hint ? 'Gợi ý ' + (track.index + 1) + '/' + track.hints.length + ' · ' + hint.text : '';
    moreHelp.hidden = !hint || track.index + 1 >= track.hints.length;
    if (hint) recordHintView(activeIssue, hint);
  }

  function showNextHint() {
    const track = hintTracks.get(activeIssue);
    if (!track || track.index + 1 >= track.hints.length) return;
    track.index++;
    renderHint();
  }

  moreHelp.addEventListener('click', showNextHint);

  function updateAssistantVisibility() {
    assistantSection.hidden = !assistantProvider || assistantProvider.backend !== selectedBackend()
      || assistantProvider.model !== llmModel.value;
  }

  function appendAssistantMessage(speaker, message, findings = []) {
    const item = document.createElement('li');
    appendText(item, 'strong', speaker);
    appendText(item, 'p', message);
    if (findings.length) {
      const evidenceList = document.createElement('ul');
      for (const finding of findings) {
        const location = finding.line ? 'Dòng ' + finding.line + ' · ' : '';
        const description = finding.evidence_id === 'ev.compile.error'
          ? finding.description : evidenceLabels[finding.evidence_id] ?? finding.description;
        appendText(evidenceList, 'li', location + bugName(finding.bug_id) + (description ? ' · ' + description : ''));
      }
      item.append(evidenceList);
    }
    assistantLog.append(item);
    assistantLog.scrollTop = assistantLog.scrollHeight;
  }

  assistantForm.addEventListener('submit', async event => {
    event.preventDefault();
    const question = assistantQuestion.value.trim();
    if (!question || !conversationId || assistantSection.hidden || assistantSubmit.disabled) return;
    const version = resultVersion;
    assistantSubmit.disabled = true;
    assistantQuestion.disabled = true;
    assistantStatus.textContent = 'Trợ lý đang trả lời…';
    try {
      const response = await fetch('/assistant/chat', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ conversation_id: conversationId, question }),
      });
      const data = await response.json();
      if (version !== resultVersion) return;
      if (!response.ok) throw new Error(data.detail || 'Không gửi được câu hỏi.');
      appendAssistantMessage('Bạn', question);
      appendAssistantMessage('Trợ lý', data.answer, data.findings);
      assistantQuestion.value = '';
      assistantStatus.textContent = '';
    } catch (error) {
      if (version === resultVersion) assistantStatus.textContent = error.message;
    } finally {
      if (version === resultVersion) {
        assistantSubmit.disabled = false;
        assistantQuestion.disabled = false;
      }
    }
  });

  function clearResult() {
    trackedHintViews = null;
    hintHistoryStatus.textContent = '';
    hintHome.append(hintSection);
    hintTracks.clear();
    activeIssue = null;
    activeHintButton = null;
    renderHint();
    summary.replaceChildren();
    feedback.textContent = '';
    feedbackSourcesList.replaceChildren();
    feedbackSources.hidden = true;
    feedbackSources.open = false;
    evidence.replaceChildren();
    repairSteps.replaceChildren();
    diagnosisMeta.replaceChildren();
    semanticNotes.replaceChildren();
    problemList.replaceChildren();
    problemInfo.hidden = true;
    problemInfo.open = false;
    learningPath.hidden = true;
    conceptSection.hidden = true;
    learningGraph.hidden = true;
    learningGraph.open = false;
    learningGraphLinks.replaceChildren();
    conceptRelationships.replaceChildren();
    conceptExtraRelationships.replaceChildren();
    conceptMore.hidden = true;
    conceptMore.open = false;
    conversationId = null;
    assistantProvider = null;
    updateAssistantVisibility();
    assistantLog.replaceChildren();
    assistantQuestion.value = '';
    assistantStatus.textContent = '';
    assistantSubmit.disabled = false;
    assistantQuestion.disabled = false;
    diagnosisDetails.hidden = true;
  }

  fetch('/exercises')
    .then(r => r.json())
    .then(exercises => {
      const grouped = {};
      exercises.forEach(ex => {
        const cat = ex.category || 'Khác';
        if (!grouped[cat]) grouped[cat] = [];
        grouped[cat].push(ex);
      });
      Object.keys(grouped).sort().forEach(cat => {
        const optGroup = document.createElement('optgroup');
        optGroup.label = `📁 ${cat}`;
        grouped[cat].forEach(ex => {
          const opt = document.createElement('option');
          opt.value = ex.problem_id;
          opt.textContent = `${ex.title} [${ex.difficulty}]`;
          opt.title = ex.source;
          optGroup.appendChild(opt);
        });
        problemSelector.appendChild(optGroup);
      });
    })
    .catch(() => {});

  openSkillProfile.addEventListener('click', async () => {
    profileDialog.showModal();
    profileList.replaceChildren();
    profileStatus.textContent = 'Đang tải hồ sơ năng lực…';
    const request = new AbortController();
    profileRequest = request;
    try {
      const response = await fetch('/learner/skills', {
        headers: {'X-Learner-ID': getLearnerId()},
        cache: 'no-store',
        signal: request.signal,
      });
      if (response.status === 404) throw new Error('Hãy khởi động lại KE_uni để tải hồ sơ năng lực.');
      if (!response.ok) throw new Error('Chưa tải được hồ sơ năng lực.');
      const data = await response.json();
      if (request.signal.aborted) return;
      profileStatus.textContent = data.submissions
        ? data.submissions + ' lượt nộp đã lưu'
        : 'Chưa có lượt nộp. Chọn một bài trong kho để bắt đầu.';
      const skills = Object.values(data.skills).sort((a, b) => b.exercises_attempted - a.exercises_attempted);
      for (const skill of skills) {
        const item = document.createElement('li');
        appendText(item, 'strong', skill.title);
        const assessed = skill.exercises_with_comparable_sample;
        const attempted = skill.exercises_attempted;
        const evidence = assessed
          ? 'Đạt ca mẫu và không có chẩn đoán ở ' + skill.exercises_passed_clean + '/' + assessed + ' bài.'
          : 'Chưa có ca mẫu đối chiếu được.';
        appendText(item, 'p', attempted ? 'Đã nộp ' + attempted + ' bài. ' + evidence : 'Chưa có lượt nộp.', 'result-meta');
        const bugs = Object.entries(skill.related_bugs).map(([bug, count]) => (bugNames[bug] ?? bug) + ' (' + count + ')');
        if (bugs.length) appendText(item, 'p', 'Lỗi liên quan · ' + bugs.join(', '), 'result-meta');
        if (attempted) {
          const hints = skill.hint_views
            ? skill.hint_views + ' lượt xem · Mức hỗ trợ cao nhất ' + skill.max_support_level + '/4'
            : 'Chưa ghi nhận lượt xem gợi ý.';
          appendText(item, 'p', hints, 'result-meta');
        }
        appendText(item, 'p', 'Bài luyện tiếp · ' + skill.next_exercise_title + '. ' + skill.practice, 'result-meta');
        profileList.append(item);
      }
    } catch (error) {
      if (!request.signal.aborted) profileStatus.textContent = error.message;
    }
  });
  profileDialog.addEventListener('close', () => profileRequest?.abort());

  async function loadHistory() {
    const problemId = problemSelector.value;
    if (!problemId || !historyBox.open) return;
    const version = ++historyVersion;
    if (!historyList.childElementCount) historyStatus.textContent = 'Đang tải lịch sử…';
    try {
      const response = await fetch('/exercises/' + encodeURIComponent(problemId) + '/history', {
        headers: {'X-Learner-ID': getLearnerId()},
        cache: 'no-store',
      });
      if (!response.ok) throw new Error(response.status);
      const data = await response.json();
      if (version !== historyVersion) return;
      historyList.replaceChildren();
      historyStatus.textContent = data.submissions.length ? '' : 'Chưa có lượt nộp được lưu cho bài này.';
      const name = id => bugNames[id] ?? id;
      for (const submission of data.submissions) {
        const item = document.createElement('li');
        const date = new Date(submission.submitted_at).toLocaleString('vi-VN', {dateStyle: 'short', timeStyle: 'short'});
        const statusText = testLabels[submission.status] ?? compileLabels[submission.status] ?? submission.status;
        appendText(item, 'strong', date + ' · ' + statusText);
        if (submission.bug_ids.length) {
          appendText(item, 'p', 'Lỗi phát hiện · ' + submission.bug_ids.map(name).join(', '), 'result-meta');
        }
        if (submission.disappeared_bug_ids.length) {
          appendText(item, 'p', 'Không còn phát hiện · ' + submission.disappeared_bug_ids.map(name).join(', '), 'result-meta');
        }
        if (submission.hint_views.length) {
          const hints = submission.hint_views.map(view =>
            'Gợi ý ' + view.display_level + (view.bug_id ? ' (' + name(view.bug_id) + ')' : ''));
          appendText(item, 'p', 'Đã xem · ' + hints.join(', '), 'result-meta');
        }
        historyList.append(item);
      }
    } catch {
      if (version === historyVersion) historyStatus.textContent = 'Chưa tải được lịch sử.';
    }
  }

  historyBox.addEventListener('toggle', () => {
    if (historyBox.open) loadHistory();
  });

  problemSelector.addEventListener('change', async () => {
    const pid = problemSelector.value;
    const version = ++exerciseVersion;
    const revision = progressRevision;
    topicProgress.hidden = !pid;
    historyVersion++;
    historyBox.hidden = !pid;
    historyBox.open = false;
    historyList.replaceChildren();
    historyStatus.textContent = '';
    if (!pid) return;
    showTopicProgress(null, 'Đang tải tiến độ…');
    try {
      const response = await fetch('/exercises/' + encodeURIComponent(pid), {
        headers: {'X-Learner-ID': getLearnerId()},
        cache: 'no-store',
      });
      if (!response.ok) throw new Error(response.status);
      const exercise = await response.json();
      if (version !== exerciseVersion) return;
      if (!exercise) throw new Error('Không tìm thấy bài tập.');
      problemStatement.value = exercise.description;
      sourceCode.value = exercise.correct_code;
      sourceCode.scrollTop = 0;
      updateSourceLineNumbers();
      testInput.value = '';
      expectedOutput.value = exercise.expected_output;
      if (revision === progressRevision) {
        if (exercise.mastery) renderTopicProgress(exercise.mastery);
        else showTopicProgress(exercise.category, 'Chưa tải được tiến độ.');
      }
    } catch {
      if (version === exerciseVersion && revision === progressRevision) {
        showTopicProgress(null, 'Chưa tải được tiến độ.');
      }
    }
  });

  form.addEventListener('submit', async (e) => {
    e.preventDefault();
    const backend = selectedBackend();
    if (backend && (llmModel.disabled || !llmModel.value)) {
      status.textContent = 'Chọn model hoặc chuyển về Rule-only.';
      status.className = 'status error';
      return;
    }
    const version = ++resultVersion;
    const selectedExerciseVersion = exerciseVersion;
    const mode = diagnosisMode.value;
    clearResult();
    setStatus('Đang chẩn đoán…', 'busy');
    const payload = {
      problem_statement: problemStatement.value,
      source_code: sourceCode.value,
      mode,
      problem_id: problemSelector.value || null,
      test_cases: [],
    };
    try {
      if (backend) {
        payload.llm = { backend, model: llmModel.value };
      }
      if (mode !== 'llm_only') {
        payload.learner_id = getLearnerId();
        payload.submission_id = newId();
        if (testInput.value || expectedOutput.value) {
          payload.test_cases.push({
            name: 'user_test',
            input_data: testInput.value,
            expected_output: expectedOutput.value,
          });
        }
      }
      const res = await fetch('/diagnose', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const data = await res.json();
      if (version !== resultVersion) return;
      if (data.mastery && selectedExerciseVersion === exerciseVersion) {
        progressRevision++;
        renderTopicProgress(data.mastery);
      }
      renderResult(data);
      if (data.history_tracked && selectedExerciseVersion === exerciseVersion && historyBox.open) loadHistory();
    } catch (err) {
      if (version !== resultVersion) return;
      setStatus('Chưa nhận được kết quả', 'error');
      appendText(summary, 'p', 'Không thể hoàn tất lượt chẩn đoán. Hãy thử lại.');
      appendText(summary, 'small', err.message, 'result-meta');
    }
  });

  clearBtn.addEventListener('click', () => {
    resultVersion++;
    clearResult();
    setStatus('Sẵn sàng');
  });

  const bugNames = {
    'bug.skipped_first_element': 'Bỏ qua phần tử đầu',
    'bug.off_by_one': 'Sai cận vòng lặp',
    'bug.array_out_of_bounds': 'Chỉ số mảng có thể vượt phạm vi',
    'bug.vector_out_of_range': 'Chỉ số vector có thể vượt phạm vi',
    'bug.compile_error': 'Lỗi biên dịch',
    'bug.wrong_loop_condition': 'Điều kiện vòng lặp chưa đúng',
    'bug.infinite_loop': 'Vòng lặp không dừng',
    'bug.null_dereference': 'Truy cập qua con trỏ null',
    'bug.dangling_pointer': 'Con trỏ trỏ đến vùng nhớ không còn hợp lệ',
    'bug.use_after_free': 'Dùng vùng nhớ đã giải phóng',
    'bug.memory_leak': 'Vùng nhớ chưa được giải phóng',
    'bug.missing_return': 'Hàm thiếu giá trị trả về',
    'bug.no_recursive_progress': 'Đệ quy chưa tiến đến điều kiện dừng',
    'bug.uninitialized_value': 'Dùng giá trị chưa khởi tạo',
    'bug.use_after_move': 'Dùng đối tượng sau khi chuyển quyền sở hữu',
    'bug.missing_virtual_destructor': 'Lớp cơ sở thiếu hàm hủy ảo',
    'bug.format_specifier_mismatch': 'Định dạng không khớp kiểu dữ liệu',
  };
  const testLabels = {
    passed: 'Đạt',
    wrong_output: 'Sai kết quả',
    not_run: 'Chưa chạy',
    output_unchecked: 'Đã chạy, chưa đối chiếu kết quả',
    timeout: 'Quá thời gian chạy',
    runtime_error: 'Lỗi khi chạy',
    execution_unavailable: 'Không chạy được chương trình',
  };
  const compileLabels = {
    timeout: 'Quá thời gian biên dịch',
    tool_unavailable: 'Không tìm thấy trình biên dịch',
    execution_unavailable: 'Không tạo được chương trình để chạy',
    compile_error: 'Lỗi biên dịch',
  };
  const evidenceLabels = {
    'ev.loop.boundary.le_length': 'Cận trên của vòng lặp có dấu bằng. Kiểm tra chỉ số cuối.',
    'ev.loop.boundary.range_unknown': 'Chưa suy ra được phạm vi chỉ số.',
    'ev.loop.boundary.starts_one': 'Vòng lặp bắt đầu từ chỉ số 1. Kiểm tra phần tử đầu.',
    'ev.array.index.skips_first': 'Vòng lặp bắt đầu từ 1 và dùng chỉ số trực tiếp, nên bỏ qua phần tử ở chỉ số 0.',
    'ev.array.index.size_access': 'Chỉ số có thể vượt phạm vi cần duyệt.',
    'ev.array.bounds.crash': 'Kiểm tra khi chạy ghi nhận truy cập ngoài phạm vi.',
    'ev.runtime.wrong_output': 'Chương trình in ra kết quả khác dự kiến.',
    'ev.loop.timeout': 'Chương trình chạy quá thời gian cho phép.',
    'ev.loop.no_progress': 'Biến điều khiển vòng lặp có thể không thay đổi.',
    'ev.function.warn_nonvoid': 'Hàm có kiểu trả về nhưng có thể kết thúc mà chưa trả về giá trị.',
    'ev.uninitialized.value': 'Biến có thể được đọc trước khi có giá trị.',
    'ev.compile.error': 'Trình biên dịch báo lỗi trong mã nguồn.',
  };
  const feedbackLabels = {
    'Diagnosis': 'Nhận định',
    'Why this is wrong': 'Nguyên nhân',
    'Consequence': 'Ảnh hưởng',
    'Next repair step': 'Bước kiểm tra hoặc sửa tiếp theo',
    'Candidate actions': 'Đề xuất của model',
  };
  const formatNumber = new Intl.NumberFormat('vi-VN', {minimumFractionDigits: 2, maximumFractionDigits: 2});
  const bugName = id => bugNames[id] ?? 'Lỗi cần kiểm tra';

  function appendText(parent, tag, value, className) {
    const element = document.createElement(tag);
    element.textContent = value;
    if (className) element.className = className;
    parent.append(element);
    return element;
  }

  function setStatus(label, state = '') {
    status.textContent = label;
    status.className = state ? 'status ' + state : 'status';
  }

  function showResultStatus(grading, bug) {
    const tests = grading?.tests ?? [];
    if (grading?.compile_status === 'compile_error') {
      setStatus('Lỗi biên dịch', 'warn');
    } else if (compileLabels[grading?.compile_status] || tests.some(test => test.status === 'execution_unavailable')) {
      setStatus('Chưa chạy được', 'warn');
    } else if (tests.some(test => ['wrong_output', 'timeout', 'runtime_error'].includes(test.status))) {
      setStatus('Chưa đạt', 'warn');
    } else if (bug) {
      setStatus('Cần xem lại', 'warn');
    } else if (tests.length && tests.every(test => test.status === 'passed')) {
      setStatus('Đạt', 'done');
    } else {
      setStatus('Đã phân tích');
    }
  }

  function renderGrading(grading, diagnosedBug, runnerSkipped) {
    const section = document.createElement('section');
    appendText(section, 'h3', 'Kiểm thử');
    summary.append(section);

    if (runnerSkipped) {
      appendText(section, 'p', 'Chưa chạy kiểm thử. Mở ứng dụng trong WSL hoặc Linux để chấm C/C++.');
      return;
    }
    const tests = grading?.tests ?? [];
    if (compileLabels[grading?.compile_status]) {
      appendText(section, 'p', compileLabels[grading.compile_status]);
      if (grading.compiler_message) appendText(section, 'pre', grading.compiler_message, 'feedback');
      return;
    }
    if (!tests.length) {
      appendText(section, 'p', 'Chưa có ca kiểm thử.');
      return;
    }

    const list = document.createElement('ul');
    list.className = 'test-results';
    for (const test of tests) {
      const item = document.createElement('li');
      const label = test.status === 'passed' && diagnosedBug ? 'Kết quả khớp' : testLabels[test.status] ?? 'Chưa xác định';
      const name = test.name === 'user_test' ? 'Tự nhập' : test.name === 'sample' ? 'Ca mẫu' : test.name;
      appendText(item, 'strong', tests.length > 1 && name ? name + ' · ' + label : label);
      if (test.status === 'wrong_output') {
        const comparison = document.createElement('dl');
        comparison.className = 'test-output';
        for (const [label, output] of [['Mong đợi', test.expected_output], ['Thực tế', test.actual_output]]) {
          const column = document.createElement('div');
          appendText(column, 'dt', label);
          appendText(column, 'dd', output == null ? 'Không có' : output === '' ? 'Trống' : output);
          comparison.append(column);
        }
        item.append(comparison);
      }
      list.append(item);
    }
    section.append(list);
    if (diagnosedBug && tests.every(test => test.status === 'passed')) {
      appendText(section, 'p', 'Kết quả kiểm thử khớp, nhưng mã nguồn vẫn có dấu hiệu lỗi cần xem lại.', 'result-meta');
    }
  }

  function renderLearningGraph(graph) {
    learningGraph.hidden = !graph?.nodes.length;
    if (learningGraph.hidden) return;

    const nodes = new Map(graph.nodes.map(node => [node.id, node]));
    const relations = {
      USES_EVIDENCE: 'dùng bằng chứng',
      DETECTS_BUG: 'nhận diện lỗi',
      REMEDIATED_BY: 'có hướng sửa',
      RECOMMENDS: 'gợi ý bài luyện tập',
      APPLIES_TO_CONCEPT: 'áp dụng cho',
      HAS_KNOWLEDGE_POINT: 'gồm kiến thức',
      PREREQUISITE_OF: 'cần biết trước khi học',
      CAUSED_BY_MISCONCEPTION: 'có thể do hiểu nhầm',
      HAS_SYMPTOM: 'có biểu hiện',
      HAS_ALGORITHM: 'đánh giá thuật toán',
      RECOMMENDS_CONCEPT: 'gợi ý ôn khái niệm',
      USES_ACTION: 'gồm bước sửa',
    };
    graphView.render(graph, relations);
    const connected = new Set();
    for (const edge of graph.edges) {
      const from = nodes.get(edge.source);
      const to = nodes.get(edge.target);
      const item = appendText(learningGraphLinks, 'li',
        from.name + ' → ' + (relations[edge.relation] ?? edge.relation) + ' → ' + to.name);
      item.title = from.source_id + ' → ' + to.source_id;
      connected.add(from.id);
      connected.add(to.id);
    }
    for (const node of graph.nodes) {
      if (!connected.has(node.id)) {
        appendText(learningGraphLinks, 'li', node.name).title = node.source_id;
      }
    }
  }

  function renderConceptMap(map) {
    conceptSection.hidden = !map?.nodes.length;
    if (conceptSection.hidden) return;

    const nodes = new Map(map.nodes.map(node => [node.id, node]));
    const relations = {
      BELONGS_TO: 'thuộc nhóm',
      HAS_KNOWLEDGE_POINT: 'gồm kiến thức',
      PREREQUISITE_OF: 'cần biết trước khi học',
    };
    const names = {
      'concept.c.array': 'Mảng',
      'concept.cpp.array': 'Mảng',
      'kp.c.array_bounds': 'Giới hạn chỉ số mảng',
      'kp.cpp.vector_bounds': 'Giới hạn chỉ số vector',
      'concept.c.comparison': 'Toán tử so sánh',
      'concept.cpp.comparison': 'Toán tử so sánh',
      'concept.c.for': 'Vòng lặp for',
      'concept.cpp.for': 'Vòng lặp for',
      'concept.cpp.range_for': 'Vòng lặp theo phạm vi',
      'concept.c.variable': 'Biến',
      'concept.c.type': 'Kiểu dữ liệu',
      'concept.c.incdec': 'Toán tử tăng và giảm',
      'concept.cpp.class_template': 'Mẫu lớp',
      'concept.cpp.iterator': 'Bộ lặp',
      'cat.c.declarations': 'Khai báo trong C',
    };
    const bounds = {
      'kp.c.array_bounds': 'Mảng có n phần tử dùng chỉ số từ 0 đến n - 1.',
      'kp.cpp.vector_bounds': 'Chỉ số hợp lệ của std::vector thỏa 0 ≤ i < size().',
    };
    const nameOf = node => names[node.id] ?? node.name;
    const edgeKey = edge => [edge.source, edge.relation, edge.target].join('|');
    const primary = map.primary_edges ?? map.edges.slice(0, 3);
    const primaryKeys = new Set(primary.map(edgeKey));
    const connected = new Set();

    function addEdge(edge, list) {
      const source = nodes.get(edge.source);
      const target = nodes.get(edge.target);
      const item = document.createElement('li');
      item.textContent = nameOf(source) + ' → ' + relations[edge.relation] + ' → ' + nameOf(target);
      item.title = bounds[target.id] ?? target.description;
      list.append(item);
      connected.add(edge.source);
      connected.add(edge.target);
    }

    for (const edge of primary) addEdge(edge, conceptRelationships);
    for (const edge of map.edges) {
      if (!primaryKeys.has(edgeKey(edge))) addEdge(edge, conceptExtraRelationships);
    }
    for (const node of map.nodes) {
      if (connected.has(node.id)) continue;
      const item = document.createElement('li');
      item.textContent = nameOf(node);
      item.title = bounds[node.id] ?? node.description;
      const list = map.edges.length === 0 && conceptRelationships.childElementCount < 3
        ? conceptRelationships : conceptExtraRelationships;
      list.append(item);
    }
    conceptMore.hidden = conceptExtraRelationships.childElementCount === 0;
  }

  function evidenceText(item) {
    const facts = item.metadata ?? {};
    const {array, index_min: first, index_max: last, extent, task_length: taskLength} = facts;
    if (item.evidence_id === 'ev.loop.boundary.task_range') {
      return array + ' được duyệt từ chỉ số ' + first + ' đến ' + last
        + '. Ca mẫu chỉ yêu cầu các chỉ số từ 0 đến ' + (taskLength - 1) + '.';
    }
    if (['ev.loop.boundary.array_range', 'ev.loop.boundary.vector_range'].includes(item.evidence_id)) {
      return array + ' được truy cập từ chỉ số ' + first + ' đến ' + last
        + '. Phạm vi hợp lệ là từ 0 đến ' + (extent - 1) + '.';
    }
    return evidenceLabels[item.evidence_id] ?? item.description;
  }

  function renderDetails(data, issues) {
    const notes = data.semantic_notes ?? [];
    const steps = data.repair_plan?.steps ?? [];
    const items = data.evidence ?? [];
    feedbackPanel.hidden = !(data.llm?.status === 'ok' || data.feedback_fallback) || !data.feedback;
    evidencePanel.hidden = items.length === 0;
    repairPanel.hidden = steps.length === 0;
    semanticPanel.hidden = notes.length === 0;
    diagnosisDetails.hidden = !data.top_bug && feedbackPanel.hidden && evidencePanel.hidden
      && repairPanel.hidden && semanticPanel.hidden;
    diagnosisDetails.open = !diagnosisDetails.hidden && hintSection.hidden;

    if (data.top_bug) {
      if (Number.isFinite(data.confidence)) {
        appendText(diagnosisMeta, 'p', 'Điểm xếp hạng · ' + formatNumber.format(data.confidence) + '/1', 'result-meta');
      }
    }
    const displayed = new Set(issues.flatMap(issue => [issue.bug_id, ...issue.related_bug_ids]));
    const otherNames = new Set((data.alternatives ?? [])
      .filter(item => !displayed.has(item.bug_id))
      .map(item => bugNames[item.bug_id] ?? item.bug_id));
    if (otherNames.size) {
      appendText(diagnosisMeta, 'p', 'Khả năng khác · ' + [...otherNames].join(', '), 'result-meta');
    }

    if (!feedbackPanel.hidden) {
      feedbackHeading.textContent = data.feedback_fallback ? 'Giải thích theo luật' : 'Giải thích từ model';
      feedback.textContent = data.feedback
        .replace(
          /^(Diagnosis|Why this is wrong|Consequence|Next repair step):[ \t]*(.*)$/gm,
          (_, heading, value) => value ? feedbackLabels[heading] + ' · ' + value : '',
        )
        .replace(/^Candidate actions$/gm, feedbackLabels['Candidate actions'])
        .replace(/\n{3,}/g, '\n\n')
        .trim();
      const sources = data.feedback_sources ?? [];
      feedbackSources.hidden = sources.length === 0;
      for (const source of sources) {
        const detail = source.detail;
        const description = detail.description ?? (detail.name
          ? detail.name + ' · ' + detail.status + ' · mong đợi: ' + detail.expected + ' · thực tế: ' + (detail.actual ?? '—')
          : detail.status ?? source.source_id);
        appendText(feedbackSourcesList, 'li', '[' + source.id + '] ' + description).title = source.source_id;
      }
    }
    for (const item of items) {
      const card = document.createElement('div');
      card.className = 'evidence-item';
      const title = appendText(card, 'p', evidenceText(item));
      title.title = item.evidence_id;
      const line = item.location?.line_start;
      appendText(card, 'small', item.source + (line ? ' · Dòng ' + line : ''), 'result-meta');
      evidence.append(card);
    }
    if (!data.grading?.compiler_message) {
      const compilerError = items.find(item => item.evidence_id === 'ev.compile.error' && item.metadata?.stderr);
      if (compilerError) appendText(evidence, 'pre', compilerError.metadata.stderr, 'feedback');
    }

    for (const step of [...steps].sort((first, second) => first.order - second.order)) {
      const line = step.location?.line_start;
      appendText(repairSteps, 'li', step.description + (line ? ' · Dòng ' + line : ''));
    }
    for (const note of notes) {
      const item = appendText(semanticNotes, 'li', note.claim);
      if (note.causal_chain?.length) appendText(item, 'p', note.causal_chain.join(' → '), 'result-meta');
    }
  }

  function renderDiagnosis(data, issues) {
    const diagnosis = document.createElement('section');
    appendText(diagnosis, 'h3', 'Chẩn đoán');
    if (issues.length) {
      if (issues.length > 1) {
        appendText(diagnosis, 'p', 'Phát hiện ' + issues.length + ' vấn đề cần xem lại.');
      }
      const list = document.createElement('ol');
      list.className = 'diagnostic-issues';
      for (const [index, issue] of issues.entries()) {
        const item = document.createElement('li');
        const name = issue.evidence.some(item => item.evidence_id === 'ev.loop.boundary.task_range')
          ? 'Duyệt thừa phần tử theo đề' : bugName(issue.bug_id);
        const title = document.createElement('div');
        title.className = 'bug-summary';
        appendText(title, 'strong', name);
        appendText(title, 'code', issue.bug_id, 'bug-code');
        item.append(title);

        const line = issue.location?.line_start;
        appendText(item, 'p', line ? 'Dòng ' + line : 'Chưa xác định được dòng', 'result-meta');
        const evidenceList = document.createElement('ul');
        evidenceList.className = 'diagnostic-issue-evidence';
        for (const evidence of issue.evidence) {
          appendText(evidenceList, 'li', evidenceText(evidence));
        }
        item.append(evidenceList);
        if (issue.related_bug_ids.length) {
          appendText(item, 'p', 'Nhãn liên quan · ' + issue.related_bug_ids.join(', '), 'result-meta');
        }
        if (hintTracks.has(index)) {
          const button = appendText(item, 'button', 'Xem gợi ý', 'issue-hint-button');
          button.type = 'button';
          button.setAttribute('aria-expanded', 'false');
          const hintSlot = document.createElement('div');
          hintSlot.id = 'issue-hints-' + index;
          item.append(hintSlot);
          button.setAttribute('aria-controls', hintSlot.id);
          button.addEventListener('click', () => {
            if (activeIssue === index) {
              button.setAttribute('aria-expanded', 'false');
              activeIssue = null;
              activeHintButton = null;
              hintHome.append(hintSection);
              renderHint();
              return;
            }

            activeHintButton?.setAttribute('aria-expanded', 'false');
            button.setAttribute('aria-expanded', 'true');
            activeIssue = index;
            activeHintButton = button;
            hintSlot.append(hintSection);
            if (hintTracks.get(index).index === -1) showNextHint();
            else renderHint();
          });
        }
        list.append(item);
      }
      diagnosis.append(list);
    } else {
      const failedTests = data.grading?.tests?.some(test =>
        ['wrong_output', 'timeout', 'runtime_error'].includes(test.status)
      );
      const diagnosisText = data.top_bug ? bugName(data.top_bug)
        : failedTests ? 'Chưa xác định được nguyên nhân từ bằng chứng hiện có.'
          : 'Chưa phát hiện lỗi trong lượt phân tích này.';
      const result = appendText(diagnosis, 'p', diagnosisText, data.top_bug ? 'bug-summary' : '');
      if (data.top_bug) appendText(result, 'code', data.top_bug, 'bug-code');
    }
    const diagnosedLines = new Set(issues.map(issue => issue.location?.line_start));
    for (const item of data.evidence ?? []) {
      const line = item.location?.line_start;
      if (item.evidence_id !== 'ev.loop.boundary.range_unknown' || diagnosedLines.has(line)) continue;
      const where = line ? ' ở dòng ' + line : '';
      appendText(diagnosis, 'p', 'Kiểm tra cận' + where
        + ' · Chỉ số nhỏ nhất và lớn nhất có nằm trong phạm vi của mảng không?', 'result-meta');
    }
    summary.append(diagnosis);
  }

  function renderResult(data) {
    if (data.mode === 'llm_only') {
      const success = data.llm.status === 'ok';
      setStatus(success ? 'Đã phân tích bằng LLM' : 'Model chưa trả kết quả', success ? 'ok' : 'error');
      const modelName = llmNames[data.llm.backend] + ' · ' + data.llm.model;
      appendText(summary, 'p', success ? 'LLM-only · ' + modelName + ' · Chỉ đọc mã nguồn'
        : data.llm_error ?? 'Model chưa trả phản hồi hợp lệ.', 'result-meta');
      renderDetails(data, []);
      return;
    }
    conversationId = data.conversation_id ?? null;
    trackedHintViews = data.history_tracked ? new Set() : null;
    assistantProvider = data.assistant_chat_available ? data.llm : null;
    updateAssistantVisibility();
    renderConceptMap(data.concept_map);
    renderLearningGraph(data.learning_graph);
    const recommendation = data.learning_path;
    learningPath.hidden = !recommendation;
    learningPathTitle.textContent = recommendation?.title ?? '';
    learningPathDescription.textContent = recommendation?.description ?? '';
    hintTracks.set(null, {hints: data.hints ?? [], index: -1});
    for (const [index, hints] of (data.issue_hints ?? []).entries()) {
      if (hints.length) hintTracks.set(index, {hints, index: -1});
    }
    if (hintTracks.size === 1) showNextHint();

    const runnerSkipped = data.debug?.analyzers?.some(item =>
      item.analyzer === 'LocalSandboxRunner' && item.status === 'skipped'
    );
    const issues = data.issues ?? [];
    const diagnosedBug = data.top_bug ?? issues[0]?.bug_id;
    showResultStatus(data.grading, diagnosedBug);
    renderGrading(data.grading, diagnosedBug, runnerSkipped);
    renderDiagnosis(data, issues);

    if (data.llm) {
      const modelName = llmNames[data.llm.backend] + ' · ' + data.llm.model;
      const message = data.llm.status === 'ok'
        ? 'Phản hồi Hybrid · ' + modelName
        : 'Đã chuyển về Rule-only. ' + (data.llm_error ?? 'Model chưa trả phản hồi hợp lệ.');
      appendText(summary, 'p', message, 'result-meta');
    }

    if (data.topic_suggestions?.length) {
      appendText(summary, 'p', 'Chủ đề gợi ý · ' + data.topic_suggestions.join(', '), 'result-meta');
    }

    for (const problem of data.matched_problems ?? []) {
      const entry = document.createElement('li');
      appendText(entry, 'strong', problem.title);
      appendText(entry, 'p', [problem.category, problem.difficulty, problem.algorithm].filter(Boolean).join(' · '), 'result-meta');
      problemList.append(entry);
    }
    problemInfo.hidden = problemList.childElementCount === 0;
    renderDetails(data, issues);
  }
});
