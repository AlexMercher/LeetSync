/**
 * @fileoverview Mode A — Latest Accepted Submission retrieval & verification.
 *
 * Strictly verifies:
 *   1. Submission belongs to the active problem slug.
 *   2. Submission status is Accepted (statusDisplay === "Accepted" / statusCode === 10).
 *   3. Language is present and normalized.
 *   4. Source code is non-empty.
 *
 * Never silently substitutes editor code on failure.
 */

import { normalizeLanguage } from "../core/language-normalizer.js";

const LEETCODE_GRAPHQL_URL = "https://leetcode.com/graphql";

const SUBMISSION_LIST_QUERY = `
query submissionList($offset: Int!, $limit: Int!, $questionSlug: String!) {
  questionSubmissionList(offset: $offset, limit: $limit, questionSlug: $questionSlug) {
    hasNext
    submissions {
      id
      title
      titleSlug
      status
      statusDisplay
      lang
      langName
      timestamp
      runtime
      memory
    }
  }
}
`;

const SUBMISSION_DETAILS_QUERY = `
query submissionDetails($submissionId: Int!) {
  submissionDetails(submissionId: $submissionId) {
    code
    timestamp
    statusCode
    lang {
      name
      verboseName
    }
    question {
      questionId
      questionFrontendId
      titleSlug
    }
  }
}
`;

/**
 * Selects the most recent accepted submission for `expectedSlug` from a list.
 * @param {Array<Record<string, unknown>>} submissions
 * @param {string} expectedSlug
 */
export function selectLatestAcceptedSubmission(submissions, expectedSlug) {
  if (!Array.isArray(submissions) || submissions.length === 0) {
    return null;
  }

  const cleanSlug = String(expectedSlug || "").trim().toLowerCase();
  const accepted = submissions.filter((sub) => {
    if (!sub || typeof sub !== "object") {
      return false;
    }
    const statusOk = sub.statusDisplay === "Accepted" || Number(sub.status) === 10;
    if (!statusOk) {
      return false;
    }
    if (sub.titleSlug && String(sub.titleSlug).trim().toLowerCase() !== cleanSlug) {
      return false;
    }
    return Boolean(sub.id);
  });

  if (accepted.length === 0) {
    return null;
  }

  accepted.sort((a, b) => Number(b.timestamp || 0) - Number(a.timestamp || 0));
  return accepted[0];
}

/**
 * Validates fetched submission details against the expected problem and accepted criteria.
 * @param {Record<string, unknown>} details
 * @param {string} expectedSlug
 * @param {Record<string, unknown>} [listEntry]
 */
export function validateSubmissionDetails(details, expectedSlug, listEntry = null) {
  if (!details || typeof details !== "object") {
    return {
      success: false,
      errorCode: "SUBMISSION_DETAILS_MISSING",
      message: "Submission details were unavailable. You may be signed out of LeetCode.",
    };
  }

  const cleanSlug = String(expectedSlug || "").trim().toLowerCase();
  const detailSlug = details.question?.titleSlug ? String(details.question.titleSlug).trim().toLowerCase() : "";
  if (detailSlug && detailSlug !== cleanSlug) {
    return {
      success: false,
      errorCode: "PROBLEM_MISMATCH",
      message: `Submission belongs to '${detailSlug}', not '${cleanSlug}'.`,
    };
  }

  const statusCode = Number(details.statusCode);
  if (Number.isFinite(statusCode) && statusCode !== 10) {
    return {
      success: false,
      errorCode: "NOT_ACCEPTED",
      message: "Selected submission is not Accepted.",
    };
  }

  const code = typeof details.code === "string" ? details.code : "";
  if (!code.trim()) {
    return {
      success: false,
      errorCode: "EMPTY_CODE",
      message: "Accepted submission returned empty source code.",
    };
  }

  const rawLang = details.lang?.name || details.lang?.verboseName || listEntry?.lang || listEntry?.langName || "";
  const langInfo = normalizeLanguage(rawLang);
  if (!langInfo.recognized) {
    return {
      success: false,
      errorCode: "UNSUPPORTED_LANGUAGE",
      message: `Unrecognized submission language: ${rawLang || "(unknown)"}.`,
    };
  }

  return {
    success: true,
    submission: {
      submissionId: listEntry?.id ? String(listEntry.id) : "",
      sourceCode: code,
      codeSource: "accepted_submission",
      submissionStatus: "Accepted",
      language: langInfo.canonical,
      languageDisplay: langInfo.displayName,
      desktopSupportedLanguage: langInfo.desktopSupported,
      rawLanguage: langInfo.raw,
      timestamp: details.timestamp || listEntry?.timestamp || null,
      runtime: listEntry?.runtime || null,
      memory: listEntry?.memory || null,
    },
  };
}

/**
 * Fetches and verifies the latest accepted submission for `titleSlug`.
 * @param {string} titleSlug
 * @param {typeof fetch} [fetchImpl]
 */
export async function fetchLatestAcceptedSubmission(titleSlug, fetchImpl = null) {
  const fetcher = fetchImpl || globalThis.fetch.bind(globalThis);
  const cleanSlug = String(titleSlug || "").trim().toLowerCase();
  if (!cleanSlug) {
    return { success: false, errorCode: "INVALID_SLUG", message: "Problem slug is required." };
  }

  try {
    const listResp = await fetcher(LEETCODE_GRAPHQL_URL, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        Accept: "application/json",
      },
      credentials: "include",
      body: JSON.stringify({
        query: SUBMISSION_LIST_QUERY,
        variables: { offset: 0, limit: 20, questionSlug: cleanSlug },
      }),
    });

    if (listResp.status === 401 || listResp.status === 403) {
      return {
        success: false,
        errorCode: "LEETCODE_UNAUTHENTICATED",
        message: "Sign in to LeetCode in this browser to retrieve accepted submissions, or switch to Current Editor Code.",
      };
    }

    if (!listResp.ok) {
      return {
        success: false,
        errorCode: "SUBMISSION_LIST_HTTP_ERROR",
        message: `Failed to query LeetCode submissions (HTTP ${listResp.status}).`,
      };
    }

    const listData = await listResp.json();
    if (Array.isArray(listData.errors) && listData.errors.length > 0) {
      return {
        success: false,
        errorCode: "GRAPHQL_ERROR",
        message: listData.errors[0].message || "LeetCode GraphQL rejected submission query.",
      };
    }

    const qList = listData?.data?.questionSubmissionList;
    if (!qList || !Array.isArray(qList.submissions)) {
      return {
        success: false,
        errorCode: "LEETCODE_UNAUTHENTICATED",
        message:
          "LeetCode did not return submissions (you may be signed out, or the endpoint changed). Try signing in or using Current Editor Code.",
      };
    }

    const latestAccepted = selectLatestAcceptedSubmission(qList.submissions, cleanSlug);
    if (!latestAccepted) {
      return {
        success: false,
        errorCode: "NO_ACCEPTED_SUBMISSION",
        message:
          "No Accepted submission found for this problem. Submit an accepted solution first, or switch code source to Current Editor Code.",
      };
    }

    const detailResp = await fetcher(LEETCODE_GRAPHQL_URL, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        Accept: "application/json",
      },
      credentials: "include",
      body: JSON.stringify({
        query: SUBMISSION_DETAILS_QUERY,
        variables: { submissionId: Number(latestAccepted.id) },
      }),
    });

    if (!detailResp.ok) {
      return {
        success: false,
        errorCode: "SUBMISSION_DETAILS_HTTP_ERROR",
        message: `Failed to fetch accepted submission details (HTTP ${detailResp.status}).`,
      };
    }

    const detailData = await detailResp.json();
    if (Array.isArray(detailData.errors) && detailData.errors.length > 0) {
      return {
        success: false,
        errorCode: "GRAPHQL_ERROR",
        message: detailData.errors[0].message || "LeetCode GraphQL error fetching submission details.",
      };
    }

    return validateSubmissionDetails(detailData?.data?.submissionDetails, cleanSlug, latestAccepted);
  } catch (err) {
    return {
      success: false,
      errorCode: "NETWORK_ERROR",
      message: `Network error fetching accepted submission: ${err.message}`,
    };
  }
}
