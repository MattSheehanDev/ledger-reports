// Serves static assets attached to this Worker. Used only for private deploys
// of generated reports; see scripts/deploy-finances.sh.
export default {
  async fetch(request, env) {
    return env.ASSETS.fetch(request);
  },
};
