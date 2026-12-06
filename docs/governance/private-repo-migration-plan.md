# DRAFT — Private repository migration plan

**Status:** Document only — not executed in Stage 2.5.

1. Confirm GitHub plan supports private repos and collaborator seats.  
2. Switch repository visibility to private in GitHub settings (CEO action).  
3. Re-authorize Render GitHub integration and GitHub Actions secrets.  
4. Verify fork/clone access for contractors; rotate deploy keys if needed.  
5. Update local remotes; confirm Actions billing unchanged on included minutes.  
**Render impact:** Auto-deploy webhooks continue if GitHub app retains access. **Cost:** GitHub private repo free for single user; Render unchanged unless new services added.