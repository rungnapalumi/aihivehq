/* Deterministic matching engine — mirrors projects/matching.py (no external AI). */
(function (root) {
  'use strict';
  var WEIGHTS = {
    technical_skills: 0.35,
    project_interests: 0.25,
    availability: 0.2,
    relevant_experience: 0.1,
    learning_objectives: 0.1,
  };

  function norm(items) {
    if (!items || !items.length) return new Set();
    return new Set(
      items
        .map(function (x) {
          return String(x).trim().toLowerCase();
        })
        .filter(Boolean)
    );
  }

  function jaccard(a, b) {
    if (!a.size && !b.size) return 0;
    if (!a.size || !b.size) return 0;
    var inter = 0;
    a.forEach(function (v) {
      if (b.has(v)) inter++;
    });
    var union = a.size + b.size - inter;
    return union ? inter / union : 0;
  }

  function coverage(required, have) {
    if (!required.size) return 1;
    var hit = 0;
    required.forEach(function (v) {
      if (have.has(v)) hit++;
    });
    return hit / required.size;
  }

  function availabilityScore(studentHours, requiredHours) {
    if (!requiredHours || requiredHours <= 0) return 1;
    if (!studentHours || studentHours <= 0) return 0;
    var ratio = studentHours / requiredHours;
    if (ratio >= 1) return 1;
    if (ratio >= 0.75) return 0.85;
    if (ratio >= 0.5) return 0.6;
    if (ratio >= 0.25) return 0.35;
    return 0.15;
  }

  function scoreStudentForProject(student, project, peerProfiles) {
    var stuSkills = norm(student.technical_skills);
    var projSkills = norm(project.required_skills || project.skills);
    var skillCov = coverage(projSkills, stuSkills);

    var stuInterests = norm(student.project_interests);
    var projInterests = norm(project.interest_tags || project.required_skills || project.skills);
    var interestScore = jaccard(stuInterests, projInterests);
    if (!interestScore && projSkills.size) interestScore = 0.5 * jaccard(stuInterests, projSkills);

    var avail = availabilityScore(student.availability_hours_per_week, project.hours_per_week);

    var stuExp = norm(student.experience_tags);
    var projExp = norm(project.experience_tags || project.required_skills || project.skills);
    var expScore = projExp.size ? jaccard(stuExp, projExp) : coverage(projSkills, stuExp);

    var stuLearn = norm(student.learning_objectives);
    var projLearn = norm(project.learning_themes || project.required_skills || project.skills);
    var learnScore = jaccard(stuLearn, projLearn);
    if (!learnScore && projSkills.size) learnScore = 0.4 * jaccard(stuLearn, projSkills);

    var components = {
      technical_skills: skillCov,
      project_interests: interestScore,
      availability: avail,
      relevant_experience: expScore,
      learning_objectives: learnScore,
    };
    var overall = 100 * Object.keys(WEIGHTS).reduce(function (sum, k) {
      return sum + components[k] * WEIGHTS[k];
    }, 0);

    var gaps = [];
    projSkills.forEach(function (s) {
      if (!stuSkills.has(s)) gaps.push(s);
    });
    gaps.sort();

    var matched = [];
    projSkills.forEach(function (s) {
      if (stuSkills.has(s)) matched.push(s);
    });
    matched.sort();

    var strengths = [];
    if (skillCov >= 0.6) strengths.push('Strong technical skill coverage for required domains');
    if (matched.length) strengths.push('Matched skills: ' + matched.slice(0, 5).join(', '));
    if (interestScore >= 0.5) strengths.push('Project interests align with this challenge');
    if (avail >= 0.85) strengths.push('Availability meets the project\'s weekly commitment');
    if (expScore >= 0.4) strengths.push('Relevant prior experience tags overlap');
    if (learnScore >= 0.4) strengths.push('Learning objectives map to project themes');
    if (!strengths.length) strengths.push('Exploratory fit — recommend mentoring support');

    var learning = gaps.slice(0, 4).map(function (g) {
      return 'Complete a short primer on ' + g;
    });
    if (!learning.length) learning = ['Review the project brief and AI tool starter kit'];

    var complementary = [];
    (peerProfiles || []).forEach(function (peer) {
      if (complementary.length >= 3) return;
      if (peer.id === student.id) return;
      var peerSkills = norm(peer.technical_skills);
      var covers = gaps.filter(function (g) {
        return peerSkills.has(g);
      });
      if (covers.length) {
        complementary.push(
          (peer.display_name || peer.id || 'Peer') + ' covers: ' + covers.slice(0, 3).join(', ')
        );
      }
    });

    return {
      overall: Math.round(overall * 10) / 10,
      components: Object.keys(components).reduce(function (acc, k) {
        acc[k] = Math.round(components[k] * 1000) / 10;
        return acc;
      }, {}),
      strengths: strengths,
      skill_gaps: gaps,
      recommended_learning: learning,
      complementary_profiles: complementary,
      weights: WEIGHTS,
      fairnessNote:
        'Matching ignores gender, appearance, age, university prestige, and other irrelevant personal characteristics. Human approval is required for final selection.',
    };
  }

  root.AIHiveProjects = root.AIHiveProjects || {};
  root.AIHiveProjects.MATCH_WEIGHTS = WEIGHTS;
  root.AIHiveProjects.scoreStudentForProject = scoreStudentForProject;
})(window);
