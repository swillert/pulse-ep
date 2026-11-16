function native_openep()
% Every stored map with a bipolar voltage surface field: fetch it as OpenEP
% userdata through the packaged MATLAB client, run openep-core's own getArea
% and getLowVoltageArea (0-0.5 mV, face rule), and compare with the areas the
% pulse-ep service returns. Writes aggregates only; no study or map names.
W = getenv('PULSE_EP_NATIVE_WORK');  % scratch directory holding the checkout as pulse-ep/
addpath(genpath(fullfile(W,'out','matlab','toolbox')));
addpath(genpath(fullfile(W,'openep-core')));
pe = pulseep.Client(getenv('PULSE_EP_BASE_URL'));
pe.login(getenv('PULSE_EP_USERNAME'), getenv('PULSE_EP_PASSWORD'));
studies = pe.studies(); rows = struct([]); bands = [0 0.5; 0.5 1.5; 1.5 1e9];
for s = 1:height(studies)
    maps = pe.maps(studies.id(s));
    for m = 1:height(maps)
        id = maps.id(m);
        try
            [~, userdata] = evalc('pe.openep(id, ''IncludePoints'', false)');
        catch
            continue
        end
        ab = userdata.surface.act_bip; if size(ab,2) < 2; continue; end; bip = ab(:,2);
        if ~any(isfinite(bip)); continue; end
        tr = userdata.surface.triRep; P = tr.Points; T = tr.ConnectivityList;
        r = struct();
        r.map = id; r.study = studies.id(s); r.vendor = char(string(studies.vendor(s)));
        r.vertices = size(P,1); r.triangles = size(T,1); r.finite_bipolar = nnz(isfinite(bip));
        e1 = P(T(:,2),:)-P(T(:,1),:); e2 = P(T(:,3),:)-P(T(:,1),:);
        r.trirep_total_cm2 = sum(0.5*vecnorm(cross(e1,e2,2),2,2))/100;
        r.openep_total_cm2 = getArea(userdata);
        r.openep_low_cm2 = getLowVoltageArea(userdata,'method','map','type','bip','threshold',[0 0.5]);
        svc = pe.areas(id, [0 0.5], 'ScalarName','voltage_bipolar','Method','openep');
        r.service_openep_low_cm2 = svc(1);
        r.abs_difference_cm2 = abs(r.openep_low_cm2 - svc(1));
        r.client_openep_bands_cm2 = reshape(pe.areas(id, bands, 'ScalarName','voltage_bipolar','Method','openep'),1,[]);
        r.client_legacy_unmasked_bands_cm2 = reshape(pe.areas(id, bands, 'ScalarName','voltage_bipolar','Method','triangle_mean','Distance',NaN),1,[]);
        r.client_contour_unmasked_bands_cm2 = reshape(pe.areas(id, bands, 'ScalarName','voltage_bipolar','Method','piecewise_linear','Distance',NaN),1,[]);
        r.client_legacy_5mm_bands_cm2 = reshape(pe.areas(id, bands, 'ScalarName','voltage_bipolar','Method','triangle_mean','Distance',5),1,[]);
        rows = [rows r]; %#ok<AGROW>
        fprintf('%s %6d vertices: OpenEP %.6f, service %.6f, |diff| %.3g cm2\n', r.vendor, r.vertices, r.openep_low_cm2, r.service_openep_low_cm2, r.abs_difference_cm2);
    end
end
[~,commit] = system(sprintf('git -C %s rev-parse HEAD', fullfile(W,'openep-core')));
out = struct('matlab', version, 'openep_core_commit', strtrim(commit), 'call', 'getLowVoltageArea(userdata,''method'',''map'',''type'',''bip'',''threshold'',[0 0.5])', ...
             'maps', rows, 'max_abs_difference_cm2', max([rows.abs_difference_cm2]), 'n_maps', numel(rows));
fid = fopen(fullfile(W,'out','native_openep.json'),'w'); fprintf(fid,'%s',jsonencode(out,'PrettyPrint',true)); fclose(fid);
fprintf('%d maps, max |difference| %.3g cm2\n', numel(rows), out.max_abs_difference_cm2);
end
