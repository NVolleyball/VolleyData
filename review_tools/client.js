/* 共用远程保存接口；业务页面负责文档内容和人工决定，不自动批准。 */
window.VolleyReview = (() => {
  const match = location.pathname.match(/^\/r\/([^/]+)\//);
  const endpoint = match ? `/api/${match[1]}/approval` : null;
  let revision, loaded = false;
  async function request(options = {}) {
    if (!endpoint) throw new Error('请通过项目审阅服务打开页面');
    const response = await fetch(endpoint, {cache: 'no-store', ...options});
    const result = await response.json();
    if (!response.ok) throw new Error(result.error || `HTTP ${response.status}`);
    revision = result.revision;
    loaded = true;
    return result.document;
  }
  return {
    enabled: Boolean(endpoint),
    load: () => request(),
    save: document => {
      if (!loaded) return Promise.reject(new Error('尚未读到远程记录，请刷新并确认服务可用'));
      return request({method: 'POST', headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({document, revision})});
    }
  };
})();
