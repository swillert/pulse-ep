function verify_openep(inputDir, jsonFile, outputFile, verificationFile)
% Compare pulse-ep aggregates with getLowVoltageArea from upstream openep-core.
% The mask is external to OpenEP. Only aggregate areas are written.
ref = jsondecode(fileread(jsonFile));
if nargin >= 4
    verification = jsondecode(fileread(verificationFile));
end
for k = 1:numel(ref)
    source = load(fullfile(inputDir, sprintf('case%d.mat', k-1)), 'userdata');
    masked = load(fullfile(inputDir, sprintf('case%d_mask.mat', k-1)), 'distance_mm');
    native(k).vertices = ref(k).vertices;
    native(k).total_cm2 = getArea(source.userdata);
    assert(abs(native(k).total_cm2 - ref(k).surface_area_cm2) < 1e-10);
    if nargin >= 4
        label = sprintf('clinical_carto_%d', ref(k).vertices);
        allRows = verification.independent_clinical_comparisons;
        rows = allRows(strcmp({allRows.case}, label));
    else
        rows = ref(k).rows;
    end
    for j = 1:numel(rows)
        radius = rows(j).radius_mm;
        userdata = source.userdata;
        if ~isempty(radius) && isfinite(radius)
            userdata.surface.act_bip(masked.distance_mm > radius, 2) = NaN;
        end
        area = getLowVoltageArea(userdata, 'method', 'map', 'type', 'bip', 'threshold', [0 0.5]);
        if nargin >= 4
            expected = rows(j).production_cm2;
        else
            expected = rows(j).production_openep_cm2;
        end
        assert(abs(area - expected) < 1e-10);
        native(k).rows(j).radius_mm = radius;
        native(k).rows(j).native_cm2 = area;
    end
end
fid = fopen(outputFile, 'w');
assert(fid >= 0);
cleanup = onCleanup(@() fclose(fid));
fprintf(fid, '%s\n', jsonencode(struct('matlab', version, 'maps', native), 'PrettyPrint', true));
end
