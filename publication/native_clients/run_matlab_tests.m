function run_matlab_tests()
% Build the toolbox from the checkout, put the PACKAGED files on the path
% (without installing, so an existing user installation is left alone), run
% tests/matlab/test_client.m against the disposable server, write a summary.
W = getenv('PULSE_EP_NATIVE_WORK');  % scratch directory holding the checkout as pulse-ep/
src = fullfile(W,'pulse-ep'); out = fullfile(W,'out','matlab');
if exist(out,'dir'); rmdir(out,'s'); end; mkdir(out);
addpath(fullfile(src,'examples','matlab'));
mltbx = build_toolbox(fullfile(out,'dist'));
rmpath(fullfile(src,'examples','matlab'));
stage = fullfile(out,'toolbox'); unzip(mltbx, stage);
addpath(genpath(stage)); cd(out);
s = struct();
s.matlab_release = version; s.arch = computer('arch');
[~,name,ext] = fileparts(mltbx); s.toolbox_file = [name ext];
s.client_resolves_to_packaged_toolbox = startsWith(which('pulseep.Client'), stage) && startsWith(which('pe_load_map'), stage);
results = runtests(fullfile(src,'tests','matlab','test_client.m'));
s.n_tests = numel(results); s.n_passed = nnz([results.Passed]);
s.n_failed = nnz([results.Failed]); s.n_incomplete = nnz([results.Incomplete]);
s.names = {results.Name}; s.passed = [results.Passed]; s.duration_s = sum([results.Duration]);
fid = fopen(fullfile(W,'out','matlab_results.json'),'w'); fprintf(fid,'%s',jsonencode(s,'PrettyPrint',true)); fclose(fid);
fprintf('MATLAB %s: %d tests, %d passed, %d failed, %d incomplete\n', version, s.n_tests, s.n_passed, s.n_failed, s.n_incomplete);
for i = find(~[results.Passed]); disp(results(i).Name); disp(results(i).Details.DiagnosticRecord(1).Report); end
end
