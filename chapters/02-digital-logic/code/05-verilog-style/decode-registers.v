reg [`FS_TO_DS_BUS_WD -1:0] fs_to_ds_bus_r;
reg ds_valid;

always @(posedge clk) begin
    if (reset || flush_sign) begin
        ds_valid <= 1'b0;
    end
    else if (ds_allowin) begin
        if ((btb_pre_error_flush && es_allowin) || branch_slot_cancel)
            ds_valid <= 1'b0;
        else
            ds_valid <= fs_to_ds_valid;
    end

    if (fs_to_ds_valid && ds_allowin) begin
        fs_to_ds_bus_r <= fs_to_ds_bus;
    end
end
