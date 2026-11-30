# Identity and Access Management on Google Cloud

Identity and Access Management (IAM) decides who can do what on which resource. A
"who" is a principal: a Google account, a group, a service account or a whole domain.
A "what" is a permission, such as `storage.objects.get`. Permissions are never given
to principals directly. They are bundled into roles, and a role is granted to a
principal on a resource. That grant is called a binding, and the set of bindings on a
resource is its allow policy.

There are three kinds of role. Basic roles (Owner, Editor and Viewer) are broad and
date from before IAM; Google advises against them in production because they grant
thousands of permissions. Predefined roles, such as Storage Object Viewer, are
maintained by Google for one service. Custom roles are made by you when no predefined
role fits, but you must then keep them up to date as services add permissions.

Policies are inherited down the resource hierarchy: organisation, folders, projects,
then resources. A role granted on a folder applies to every project inside it. An
allow policy can't take away access granted higher up; for that, Google Cloud has deny
policies, which are checked before allow policies.

Service accounts are identities for workloads rather than people. A Cloud Run service
runs as a service account, and its code gets short-lived credentials from the metadata
server, so no key file is needed. Downloading service account keys is discouraged
because a leaked key works from anywhere until it is revoked. Workload Identity
Federation lets systems outside Google Cloud, such as GitHub Actions, swap their own
short-lived tokens for Google credentials, again without keys.

The principle of least privilege says each principal should get only the permissions
it needs. IAM Recommender helps by spotting permissions a principal has not used in
the last 90 days and suggesting a smaller role.
